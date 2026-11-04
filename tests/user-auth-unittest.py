# Test suite for user authentication in the Armadillex application.
# This test suite covers:
# - User registration
# - Password hashing and storage validation
# - Duplicate username prevention
# - Login validation
# - Session creation and management
# - User logout

import tempfile
import unittest
from pathlib import Path

from werkzeug.security import check_password_hash

from armadillex import create_app
from armadillex.db import get_db, init_db


class AuthenticationTests(unittest.TestCase):
	"""Exercise registration, password hashing, login, and session handling."""

	TEST_USERNAME = 'test-analyst'
	TEST_PASSWORD = 'S3cret!Pass'

	def setUp(self):
		self.temp_dir = tempfile.TemporaryDirectory()
		database = Path(self.temp_dir.name) / 'test.sqlite'
		self.app = create_app({
			'TESTING': True,
			'SECRET_KEY': 'test-secret-key',
			'DATABASE': str(database),
		})
		with self.app.app_context():
			init_db()
		self.client = self.app.test_client()

	def tearDown(self):
		self.temp_dir.cleanup()

	def register(self, username=TEST_USERNAME, password=TEST_PASSWORD):
		return self.client.post('/auth/register', data={
			'username': username,
			'password': password,
			'confirm_password': password,
		})

	def test_registration_stores_a_hashed_password(self):
		response = self.register()

		self.assertEqual(response.status_code, 302)
		self.assertTrue(response.headers['Location'].endswith('/auth/login'))
		with self.app.app_context():
			user = get_db().execute(
				'SELECT username, password FROM user WHERE username = ?',
				(self.TEST_USERNAME,),
			).fetchone()

		self.assertIsNotNone(user)
		self.assertEqual(user['username'], self.TEST_USERNAME)
		self.assertNotEqual(user['password'], self.TEST_PASSWORD)
		self.assertTrue(check_password_hash(user['password'], self.TEST_PASSWORD))

	def test_registration_rejects_mismatched_passwords(self):
		response = self.client.post('/auth/register', data={
			'username': self.TEST_USERNAME,
			'password': self.TEST_PASSWORD,
			'confirm_password': 'different-password',
		})

		self.assertEqual(response.status_code, 200)
		self.assertIn(b'Passwords do not match.', response.data)
		with self.app.app_context():
			user = get_db().execute(
				'SELECT id FROM user WHERE username = ?',
				(self.TEST_USERNAME,),
			).fetchone()
		self.assertIsNone(user)

	def test_registration_rejects_duplicate_usernames(self):
		self.register()

		response = self.register()

		self.assertEqual(response.status_code, 200)
		self.assertIn(
			f'User {self.TEST_USERNAME} is already registered.'.encode(),
			response.data,
		)

	def test_login_accepts_correct_password_and_opens_dashboard(self):
		self.register()

		response = self.client.post('/auth/login', data={
			'username': self.TEST_USERNAME,
			'password': self.TEST_PASSWORD,
		})

		self.assertEqual(response.status_code, 302)
		self.assertTrue(response.headers['Location'].endswith('/dashboard'))
		with self.client.session_transaction() as session:
			self.assertIsNotNone(session.get('user_id'))
		self.assertEqual(self.client.get('/dashboard').status_code, 200)

	def test_login_rejects_unknown_user_and_wrong_password(self):
		self.register()

		for username, password in (
			('missing-user', self.TEST_PASSWORD),
			(self.TEST_USERNAME, 'wrong-password'),
		):
			with self.subTest(username=username):
				response = self.client.post('/auth/login', data={
					'username': username,
					'password': password,
				})

				self.assertEqual(response.status_code, 200)
				self.assertIn(b'Incorrect username or password.', response.data)
				with self.client.session_transaction() as session:
					self.assertNotIn('user_id', session)

	def test_dashboard_redirects_when_user_is_not_logged_in(self):
		response = self.client.get('/dashboard')

		self.assertEqual(response.status_code, 302)
		self.assertTrue(response.headers['Location'].endswith('/auth/login'))

	def test_logout_clears_session_and_protects_dashboard(self):
		self.register()
		self.client.post('/auth/login', data={
			'username': self.TEST_USERNAME,
			'password': self.TEST_PASSWORD,
		})

		response = self.client.get('/auth/logout')

		self.assertEqual(response.status_code, 302)
		self.assertTrue(response.headers['Location'].endswith('/'))
		with self.client.session_transaction() as session:
			self.assertNotIn('user_id', session)
		self.assertTrue(
			self.client.get('/dashboard').headers['Location'].endswith('/auth/login')
		)


if __name__ == '__main__':
	unittest.main()
