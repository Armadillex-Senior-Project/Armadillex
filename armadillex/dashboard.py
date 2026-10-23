# dashboard.py: the pages a logged in user sees after logging in
#
#   /dashboard            home()      the dashboard page: how many logs were uploaded, and how many were analyzed
#   /dashboard/upload     upload()    File picker. POST validates and saves the files, sends each through Logstash into Elasticsearch 
#									  (stamped with the user id and dataset 0, meaning not yet analyzed), then deletes the saved copy
#   /dashboard/analyze    analyze()   A placeholder until Analyze reads from Elasticsearch

# Every page uses @login_required to ensure the user is logged in

# Flow: Upload goes from Flask, to Logstash, to Elasticsearch in one go, and nothing is kept on disk
import os, time

from flask import (
	Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for
)
from werkzeug.utils import secure_filename

from armadillex.auth import login_required
from armadillex.db import get_db
from armadillex.upload import extensions, max_file_size
from armadillex.logstash import (
	LogstashError, forward_file, is_ready
)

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

# Joins file names for messages, EX: ['a.txt', 'b.txt', 'c.txt'] becomes "a.txt, b.txt and c.txt"
def join_names(names):
	names = list(names)
	if len(names) <= 1:
		return ''.join(names)
	return ', '.join(names[:-1]) + ' and ' + names[-1]


# The main dashboard: shows how many logs this user has uploaded, and how many have been processed and analyzed
@bp.route('/dashboard')
@login_required
def home():
	return render_template('dashboard.html', counts=upload_counts())

# This user's totals from the upload table, EX: counts['uploaded'] = 5, counts['analyzed'] = 4
# COUNT(*) counts every upload row; COUNT(analyzed) only counts rows where analyzed has a time (Analyze finished)
def upload_counts():
	return get_db().execute(
		'SELECT COUNT(*) AS uploaded, COUNT(analyzed) AS analyzed FROM upload WHERE user_id = ?',
		(g.user['id'],),
	).fetchone()

# Route for the upload page. GET shows the file picker, POST checks and saves the files, sends each through Logstash into Elasticsearch
# Files sent through Logstash are labeled with the user id and dataset id of 0, meaning not yet analyzed, then deletes the saved copy
# The page uploads in the background (XMLHTTPRequest) to show progress and gets JSON back.
# Without JavaScript, the form posts normally and shows flash messages.
@bp.route('/dashboard/upload', methods=('GET', 'POST'))
@login_required
def upload():
	if request.method == 'POST':

		# Check the files and save them to disk
		errors, saved = save_uploads()

		# Logstash has to be running before anything can be sent
		# deletes files already saved
		if not is_ready():
			errors.append('Logstash is not running, so nothing was processed. Start Logstash and upload again.')
			for filename, path in saved:
				os.remove(path)
			saved = []
		
		sent = []

		# Attempt to send the file with Logstash. If it worked, add it to sent
		# if Logstash had an error, tell the user
		# if there was any other kind of error, tell the user it could not be processed, log to the console for debugging
		# remove the saved files from the uploads folder
		for (filename, path) in saved:
			try:
				forward_file(path, filename, g.user['username'], user_id=g.user['id'], dataset_id=0)
				sent.append(filename)
			except LogstashError as error:
				errors.append(f'{filename} was not processed: {error}')
			except Exception:
				errors.append(f'{filename} could not be processed')
				current_app.logger.exception('Unexpected error sending ' + filename)
			finally:
				try:
					os.remove(path)
				except OSError:
					current_app.logger.warning('Leftover file')

		# Answer the page. If no files made it, then send errors with 400
		# otherwise, send the good file names and errors
		if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
			if not sent:
				return jsonify(error='\n'.join(errors)), 400
			return jsonify(filenames=sent, errors=errors)

		# No JavaScript, show the messages on the page and come back to it
		for error in errors:
			flash(error)

		if not sent:
			return redirect(url_for('dashboard.upload'))

		flash(f'Uploaded and processed {join_names(sent)}. Click Analyze to check your logs for anomalies.')
		return redirect(url_for('dashboard.upload'))

	# Show the upload page
	return render_template(
		'upload.html',
		extensions=sorted(extensions),
		max_bytes=max_file_size,
		max_size=max_size,
	)

# Checks each uploaded file and saves the accepted ones into the instance uploads folder
# Returns (errors, saved): a message for every rejected file, and (filename, saved path) for every saved file
# One bad file does not stop the others from being saved
def save_uploads():
	# getlist gives every file picked in the "logfile" input (one or many). Empty names mean nothing was picked
	files = [file for file in request.files.getlist('logfile') if file.filename]

	if not files:
		return ['Please choose a file to upload.'], []

	errors = []
	saved = []
	allowed = ' and '.join('.' + ext for ext in sorted(extensions))  # EX: ".csv and .txt and .log"
	# each file is checked on its own; "continue" skips a rejected file and moves on to the next one
	for index, file in enumerate(files):
		# secure_filename strips paths and unsafe characters from the name
		filename = secure_filename(file.filename)
		# the part after the last dot, EX: "System.Log.TXT" gives "txt"
		extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
		if extension not in extensions:
			errors.append(f'{file.filename} was rejected. Only {allowed} files are allowed.')
			continue

		# max_file_size is for each file. seek to the end to find the size, then go back to the start
		# (upload.js already skips files over the limit, so this catches uploads made without the page)
		file.stream.seek(0, os.SEEK_END)
		size = file.stream.tell()
		file.stream.seek(0)
		if size > max_file_size:
			errors.append(f'{file.filename} was rejected. It is larger than {max_size}, the max size for each file.')
			continue

		# .txt and .csv are plain text, so a null byte means a binary file was renamed to look like one
		# only the first 8 KB is checked, which is enough to catch renamed binaries without reading a huge file twice
		if b'\x00' in file.stream.read(8192):
			errors.append(f'{file.filename} was rejected. It is not a text file.')
			continue
		file.stream.seek(0)  # go back to the start so the whole file is saved

		# prefix with the user id, time and position so uploads never overwrite each other, even with the same name
		saved_name = f"{g.user['id']}_{int(time.time())}_{index}_{filename}"
		path = os.path.join(current_app.config['UPLOAD_FOLDER'], saved_name)
		file.save(path)
		saved.append((filename, path))

	return errors, saved

# Placeholder for analyze
@bp.route('/dashboard/analyze', methods=('POST',))
@login_required
def analyze():
	flash('Analysis is not available yet')
	return redirect(url_for('dashboard.upload'))