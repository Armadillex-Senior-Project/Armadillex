# dashboard.py: the pages a logged in user sees after logging in
#
#   /dashboard            home()      the dashboard page: how many logs were uploaded, and how many were analyzed
#   /dashboard/upload     upload()    pick one or more log files and upload them (saves them, does not analyze yet)
#   /dashboard/analyze    analyze()   the Analyze button: sends the uploaded files through Logstash and saves the results
#   /dashboard/analysis   analysis()  shown after Analyze: which files were analyzed, and how many logs were uploaded
#
# The flow: Upload saves each file in instance/uploads and adds a row to the upload table, then gives back the
# upload ids. Analyze takes those ids, sends each file to Logstash (logstash.py), and saves every analyzed line
# as a row in the log_event table. Every page uses @login_required, and users only ever see their own uploads.

import os, time

from flask import (
	Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for
)
from werkzeug.utils import secure_filename

from armadillex.auth import login_required
from armadillex.db import get_db
from armadillex.upload import extensions, max_file_size
from armadillex.logstash import (
	LogstashError, clean_results, forward_file, is_ready, is_running, read_results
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

# Route for the upload page. GET shows the file picker, POST checks and saves one or more files
# The Analyze button stays greyed out until files are uploaded, then sends those uploads through Logstash
# The upload page sends the files in the background (XMLHttpRequest) so it can show progress, and gets a JSON result back
# Without JavaScript the form posts normally and comes back to ?upload=<id>&upload=<id> so the Analyze button is ready
@bp.route('/dashboard/upload', methods=('GET', 'POST'))
@login_required
def upload():
	if request.method == 'POST':
		# check and save the files, then add a row to the upload table for each saved file
		errors, saved = save_uploads()
		upload_ids = [record_upload(filename, path) for filename, path in saved]
		filenames = [filename for filename, path in saved]

		# upload.js sends this header, so this is the JavaScript upload and it wants JSON back
		if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
			# every file was rejected: 400 tells upload.js to show the errors in red
			if not saved:
				return jsonify(error='\n'.join(errors)), 400
			# upload_ids go into the Analyze form; errors are the rejected files, shown in their own red box
			return jsonify(filenames=filenames, upload_ids=upload_ids, errors=errors)

		# no JavaScript: show the messages on the page and come back to it
		for error in errors:
			flash(error)
		if not saved:
			return redirect(url_for('dashboard.upload'))
		them = 'it' if len(filenames) == 1 else 'them'
		flash(f'Uploaded {join_names(filenames)}. Click Analyze to send {them} through Logstash.')
		return redirect(url_for('dashboard.upload', upload=upload_ids))

	# ?upload=<id> comes back from an upload or a failed analysis, so Analyze is ready for those files
	upload_ids = [upload['id'] for upload in find_uploads(request.args.getlist('upload', type=int))]

	return render_template(
		'upload.html',
		extensions=sorted(extensions),
		max_bytes=max_file_size,
		max_size=max_size,
		upload_ids=upload_ids,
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
	allowed = ' and '.join('.' + ext for ext in sorted(extensions))  # EX: ".csv and .txt"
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

# Adds a saved upload to the upload table and returns its id
# analyzed stays empty (NULL) until Analyze finishes, which is how the app tells uploaded and analyzed files apart
def record_upload(filename, path):
	db = get_db()
	cursor = db.execute(
		'INSERT INTO upload (user_id, filename, path) VALUES (?, ?, ?)',
		(g.user['id'], filename, path),
	)
	db.commit()
	return cursor.lastrowid

# Returns the logged in user's uploads with these ids, in upload order. Other users' uploads are never returned
def find_uploads(upload_ids):
	if not upload_ids:
		return []
	# one ? per id, EX: 3 ids gives "?, ?, ?". The ids are passed separately, so this is safe from SQL injection
	placeholders = ', '.join('?' * len(upload_ids))
	return get_db().execute(
		f'SELECT * FROM upload WHERE user_id = ? AND id IN ({placeholders}) ORDER BY id',
		(g.user['id'], *upload_ids),
	).fetchall()

# Placeholder for analyze
@bp.route('/dashboard/analyze', methods=('POST',))
@login_required
def analyze():
	flash('Analysis is not available yet')
	return redirect(url_for('dashboard.upload'))

# Shown after an analysis: which files were analyzed, and how many log files the user has uploaded
@bp.route('/dashboard/analysis')
@login_required
def analysis():
	# the files that were just analyzed, named at the top of the page. Ids that are not analyzed (or not this user's) are skipped
	uploads = [upload for upload in find_uploads(request.args.getlist('upload', type=int)) if upload['analyzed']]
	if not uploads:
		return redirect(url_for('dashboard.upload'))

	# this page only shows Logs Uploaded; both counts are on the main dashboard (home)
	return render_template(
		'analysis.html',
		filenames=join_names(upload['filename'] for upload in uploads),
		file_count=len(uploads),
		counts=upload_counts(),
	)