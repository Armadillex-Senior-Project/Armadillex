# Test suite for log upload functionality in the Armadillex application. 
# This test suite covers:
# - Log file uploads
# - File type validation
# - Event forwarding to Logstash
# - User metadata attachment to uploaded events
# - Upload cleanup and file removal
# - Logstash availability checks
# - Access control and authentication for uploads

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from armadillex import create_app
from armadillex.db import get_db, init_db


class LogUploadTests(unittest.TestCase):
	def setUp(self):
		self.temp_dir = tempfile.TemporaryDirectory()
		database = Path(self.temp_dir.name) / 'test.sqlite'
		self.app = create_app({
			'TESTING': True,
			'SECRET_KEY': 'test-secret-key',
			'DATABASE': str(database),
		})
		upload_folder = Path(self.temp_dir.name) / 'uploads'
		upload_folder.mkdir()
		self.app.config['UPLOAD_FOLDER'] = str(upload_folder)
		with self.app.app_context():
			init_db()
			cursor = get_db().execute(
				'INSERT INTO user (username, password) VALUES (?, ?)',
				('upload-analyst', generate_password_hash('test-password')),
			)
			get_db().commit()
			self.user_id = cursor.lastrowid

		self.client = self.app.test_client()
		with self.client.session_transaction() as session:
			session['user_id'] = self.user_id

	def tearDown(self):
		self.temp_dir.cleanup()

	def post_upload(self, filename, content):
		return self.client.post(
			'/dashboard/upload',
			data={'logfile': (BytesIO(content), filename)},
			headers={'X-Requested-With': 'XMLHttpRequest'},
		)

	def test_upload_forwards_events_with_user_metadata_and_cleans_file(self):
		sent_batches = []
		with (
			patch('armadillex.dashboard.is_ready', return_value=True),
			patch('armadillex.dashboard.is_up', return_value=True),
			patch('armadillex.dashboard.count_waiting', side_effect=[0, 2]),
			patch('armadillex.dashboard.count_analyzed', return_value=0),
			patch(
				'armadillex.logstash.send_batch',
				side_effect=lambda batch: sent_batches.append(batch),
			),
		):
			response = self.post_upload(
				'events.txt',
				b'first event\n\nsecond event\n',
			)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json['filenames'], ['events.txt'])
		self.assertEqual(response.json['errors'], [])
		self.assertEqual(response.json['waiting'], 2)
		self.assertEqual(response.json['analyzed'], 0)
		self.assertEqual(len(sent_batches), 1)
		self.assertEqual(len(sent_batches[0]), 2)
		self.assertEqual(
			[event['message'] for event in sent_batches[0]],
			['first event', 'second event'],
		)
		for event in sent_batches[0]:
			self.assertEqual(event['file'], 'events.txt')
			self.assertEqual(event['uploaded_by'], 'upload-analyst')
			self.assertEqual(event['user_id'], self.user_id)
			self.assertEqual(event['dataset_id'], 0)
		self.assertEqual(
			list(Path(self.app.config['UPLOAD_FOLDER']).iterdir()),
			[],
		)

	def test_upload_rejects_unsupported_file_without_forwarding(self):
		with (
			patch('armadillex.dashboard.is_ready', return_value=True),
			patch('armadillex.dashboard.is_up', return_value=True),
			patch('armadillex.dashboard.forward_file') as forward_file,
		):
			response = self.post_upload('events.exe', b'not a log')

		self.assertEqual(response.status_code, 400)
		self.assertIn('Only .csv, .log, and .txt files are allowed', response.json['error'])
		forward_file.assert_not_called()
		self.assertEqual(
			list(Path(self.app.config['UPLOAD_FOLDER']).iterdir()),
			[],
		)

	def test_upload_reports_unavailable_logstash_and_cleans_saved_file(self):
		with (
			patch('armadillex.dashboard.is_ready', return_value=False),
			patch('armadillex.dashboard.is_up', return_value=True),
			patch('armadillex.dashboard.forward_file') as forward_file,
		):
			response = self.post_upload('events.txt', b'one event\n')

		self.assertEqual(response.status_code, 400)
		self.assertIn('Logstash is not running', response.json['error'])
		forward_file.assert_not_called()
		self.assertEqual(
			list(Path(self.app.config['UPLOAD_FOLDER']).iterdir()),
			[],
		)

	def test_upload_requires_authentication(self):
		with self.client.session_transaction() as session:
			session.clear()

		response = self.client.post(
			'/dashboard/upload',
			data={'logfile': (BytesIO(b'one event\n'), 'events.txt')},
		)

		self.assertEqual(response.status_code, 302)
		self.assertTrue(response.headers['Location'].endswith('/auth/login'))


if __name__ == '__main__':
	unittest.main()
