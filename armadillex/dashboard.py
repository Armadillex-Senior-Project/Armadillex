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

# Sends each uploaded file through Logstash, which breaks each line into level, priority, event ID, etc.
# Logstash writes the parsed events to a results file, which are saved in the log_event table (the index for now)
# Files stay saved even if this fails, so Analyze can be clicked again for the ones that failed
@bp.route('/dashboard/analyze', methods=('POST',))
@login_required
def analyze():
	# the Analyze form has one hidden "upload" field per uploaded file; find_uploads skips ids that are not this user's
	uploads = find_uploads(request.form.getlist('upload', type=int))
	if not uploads:
		flash('Please upload a file before clicking Analyze.')
		return redirect(url_for('dashboard.upload'))

	# check once before sending anything, so the user gets a clear message instead of waiting for retries
	if not is_ready():
		names = join_names(upload['filename'] for upload in uploads)
		was = 'was' if len(uploads) == 1 else 'were'
		# Logstash is up but nothing listens on logstash_url: it was started with a different pipeline (-f something.conf)
		if is_running():
			flash(
				f'Logstash is running, but not the Armadillex pipeline, so {names} {was} not analyzed. '
				r'Close Logstash and start it again with C:\logstash\logstash-9.5.5\bin\logstash.bat '
				'(nothing after it, no -f), then click Analyze again.'
			)
		else:
			flash(f'Logstash is not running, so {names} {was} not analyzed. Start Logstash and click Analyze again.')
		return redirect(url_for('dashboard.upload', upload=[upload['id'] for upload in uploads]))

	clean_results(current_app.config['RESULTS_FOLDER'])
	analyzed = []   # ids that went through Logstash
	failed = []     # ids that did not, so the user can try them again
	# one file at a time; a file that fails does not stop the rest
	for upload in uploads:
		try:
			analyze_upload(upload)
			analyzed.append(upload['id'])
		except LogstashError as error:
			flash(f"Analyzing {upload['filename']} failed: {error}")
			failed.append(upload['id'])

	# go back so Analyze can retry only the files that failed
	if failed:
		if analyzed:
			names = join_names(upload['filename'] for upload in uploads if upload['id'] in analyzed)
			was = 'was' if len(analyzed) == 1 else 'were'
			flash(f'{names} {was} analyzed.')
		return redirect(url_for('dashboard.upload', upload=failed))

	# everything worked: show the counts page, EX: /dashboard/analysis?upload=4&upload=5
	return redirect(url_for('dashboard.analysis', upload=analyzed))

# Sends one upload through Logstash and saves the analyzed events. Raises LogstashError if Logstash could not finish
def analyze_upload(upload):
	# a new results file for every analysis, so analyzing the same upload twice never mixes old and new events
	# EX: upload 4 analyzed at 1792551374000 ms writes instance/analyzed/4_1792551374000.ndjson
	analysis_id = f"{upload['id']}_{int(time.time() * 1000)}"
	results_path = os.path.join(current_app.config['RESULTS_FOLDER'], analysis_id + '.ndjson')

	# 1. send every line to Logstash. analysis_id goes with each line, and Logstash uses it to name the results file
	sent = forward_file(
		upload['path'], upload['filename'], g.user['username'],
		upload_id=upload['id'], analysis_id=analysis_id,
	)
	# 2. read the analyzed lines back from the results file and save them in the log_event table
	save_events(upload['id'], read_results(results_path, sent))

	# 3. the results are in the database now, so the file is not needed any more

	try:
		os.remove(results_path)
	except OSError:
		pass  # Logstash still has it open; clean_results removes it later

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

# Replaces the upload's saved events with the analyzed events from Logstash, in batches
# Everything is undone if Logstash stops part way, so an upload never ends up half analyzed
def save_events(upload_id, events):
	db = get_db()
	count = 0
	batch = []
	try:
		# remove events from an earlier analysis of the same upload, so nothing is counted twice
		db.execute('DELETE FROM log_event WHERE upload_id = ?', (upload_id,))
		# events comes from read_results, one at a time, and is saved 1000 rows at a time
		for event in events:
			batch.append(event_row(upload_id, event))
			if len(batch) == 1000:
				insert_events(db, batch)
				count += len(batch)
				batch = []
		insert_events(db, batch)
		count += len(batch)
		# mark the upload as analyzed, which is what "Logs Processed & Analyzed" counts
		db.execute(
			'UPDATE upload SET analyzed = CURRENT_TIMESTAMP, events = ? WHERE id = ?', (count, upload_id)
		)
		# nothing is kept until commit, so a failure before this point leaves the database as it was
		db.commit()
	except Exception:
		db.rollback()
		raise
	return count

# Saves many rows with one call (executemany), which is much faster than one INSERT per row
def insert_events(db, rows):
	db.executemany(
		'INSERT INTO log_event (upload_id, line_number, priority, level, event_time, timestamp,'
		' source, event_id, task_category, message) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
		rows,
	)

# Turns one event from Logstash into a log_event row
# Event Viewer rows keep their text in "description"; other .csv rows have no message, so their columns are shown instead
# The fields (level, priority, event_id, ...) are the ones Logstash added in logstash/armadillex.conf
# .get() gives None for a field Logstash could not find, EX: a plain text line has no event_id
def event_row(upload_id, event):
	message = event.get('description') or event.get('message')
	if not message:
		message = ', '.join(f'{name}: {value}' for name, value in (event.get('csv') or {}).items() if value)
	return (
		upload_id, event.get('line_number'), event.get('priority'), event.get('level'), event.get('event_time'),
		event.get('@timestamp'), event.get('source'), event.get('event_id'), event.get('task_category'), message,
	)
