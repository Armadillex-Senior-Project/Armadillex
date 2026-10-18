import os, time

from flask import (
	Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from armadillex.auth import login_required
from armadillex.db import extensions, max_file_size
from armadillex.logstash import LogstashError, forward_file

# Blueprint named dashboard
bp = Blueprint('dashboard', __name__)

# Turns a number of bytes into readable text, EX: 2 * pow(1024, 4) becomes "2 TB"
def format_size(size):
	for unit in ('B', 'KB', 'MB', 'GB'):
		if size < 1024:
			return f'{size:g} {unit}'
		size /= 1024
	return f'{size:g} TB'

max_size = format_size(max_file_size)


@bp.route('/dashboard')
@login_required
def home():
	return render_template('dashboard.html')

# Route for the upload page. GET shows the file picker, POST checks and saves the file, then forwards it to Logstash
# The upload page sends the file in the background (XMLHttpRequest) so it can show progress, and gets a JSON result back
# Without JavaScript the form posts normally and the result is flashed on the upload page
@bp.route('/dashboard/upload', methods=('GET', 'POST'))
@login_required
def upload():
	if request.method == 'POST':
		error, filename, path = save_upload()
		status = 400
		events = 0

		# the file stays saved in the uploads folder even if Logstash is down, so it can be sent again later
		if not error:
			try:
				events = forward_file(path, filename, g.user['username'])
			except LogstashError as logstash_error:
				error = f'{filename} was saved, but sending it to Logstash failed: {logstash_error}'
				status = 502

		if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
			if error:
				return jsonify(error=error), status
			return jsonify(filename=filename, events=events)

		flash(error or f'Uploaded {filename} and sent {events} lines to Logstash.')
		return redirect(url_for('dashboard.upload'))

	return render_template(
		'upload.html',
		extensions=sorted(extensions),
		max_bytes=max_file_size,
		max_size=max_size,
	)

# Checks the uploaded file and saves it into the instance uploads folder
# Returns (error, None, None) if the file is rejected, or (None, filename, saved path) if it was saved
def save_upload():
	# files bigger than MAX_CONTENT_LENGTH are rejected when the upload is read
	try:
		file = request.files.get('logfile')
	except RequestEntityTooLarge:
		return f'File is too large. The max size is {max_size}.', None, None

	if file is None or file.filename == '':
		return 'Please choose a file to upload.', None, None

	# secure_filename strips paths and unsafe characters from the name
	filename = secure_filename(file.filename)
	extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
	if extension not in extensions:
		allowed = ' and '.join('.' + ext for ext in sorted(extensions))
		return f'{file.filename} was rejected. Only {allowed} files are allowed.', None, None

	# .txt and .csv are plain text, so a null byte means a binary file was renamed to look like one
	if b'\x00' in file.stream.read(8192):
		return f'{file.filename} was rejected. It is not a text file.', None, None
	file.stream.seek(0)

	# prefix with the user id and time so uploads never overwrite each other
	saved_name = f"{g.user['id']}_{int(time.time())}_{filename}"
	path = os.path.join(current_app.config['UPLOAD_FOLDER'], saved_name)
	file.save(path)

	return None, filename, path
