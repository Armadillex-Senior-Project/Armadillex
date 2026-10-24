# dashboard.py: the pages a logged in user sees after logging in
#
#   /dashboard            home()     	the dashboard page
#   /dashboard/upload     upload()    	File picker. POST validates and saves the files, sends each through Logstash into Elasticsearch 
#									  	(stamped with the user id and dataset 0, meaning not yet analyzed), then deletes the saved copy
#										It also shows the analyzed and waiting counts in the GET
#   /dashboard/analyze    analyze()   	A placeholder until Analyze reads from Elasticsearch

# Every page uses @login_required to ensure the user is logged in

# Flow: Upload goes from Flask, to Logstash, to Elasticsearch in one go, and nothing is kept on disk

import os, time

from flask import (
	Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for
)

from armadillex.auth import login_required
from armadillex.upload import extensions, max_file_size, max_size, join_names, save_uploads
from armadillex.logstash import (
	LogstashError, forward_file, is_ready
)
from armadillex.elasticsearch import count_waiting, count_analyzed, is_up

# Blueprint named dashboard
bp = Blueprint('dashboard', __name__)

# The main dashboard
@bp.route('/dashboard')
@login_required
def home():
	return render_template('dashboard.html')

# Route for the upload page. GET shows the file picker, POST checks and saves the files, sends each through Logstash into Elasticsearch
# Files sent through Logstash are labeled with the user id and dataset id of 0, meaning not yet analyzed. Then it deletes the saved copy
# The page uploads in the background (XMLHttpRequest) to show progress and gets JSON back.
# Without JavaScript, the form posts normally and shows flash messages.
@bp.route('/dashboard/upload', methods=('GET', 'POST'))
@login_required
def upload():
	if request.method == 'POST':

		# Check the files and save them to disk
		errors, saved = save_uploads()

		# Logstash and Elasticsearch has to be running before anything can be sent
		# deletes files already saved if there is an error
		problem = None
		if not is_ready():
			problem = 'Logstash is not running, is using the wrong config, or is still starting, so nothing was processed. Ensure Logstash is running and try again.'
		elif not is_up():
			problem = 'Elasticsearch is not running, does not have the correct certificate, password env, home env, or is still starting. Ensure Elasticsearch is running and try again.'
		
		if problem:
			errors.append(problem)
			for filename, path in saved:
				os.remove(path)
			saved = []

		# count the number of events in elasticsearch before the upload, so we can update the waiting and analyzed buttons in real time on the upload page
		before = None
		if saved:
			before = count_waiting(g.user['id'])
		total_events = 0
		
		sent = []

		# Attempt to send the file with Logstash. If it worked, add it to sent
		# if Logstash had an error, tell the user
		# if there was any other kind of error, tell the user it could not be processed, log to the console for debugging
		# remove the saved files from the uploads folder
		for (filename, path) in saved:
			try:
				lines = forward_file(path, filename, g.user['username'], user_id=g.user['id'], dataset_id=0)
				if (lines == 0):
					errors.append(f'{filename} has no log lines')
				else:
					sent.append(filename)
					total_events += lines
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

		waiting = None
		analyzed = None
		# only wait if we have a starting count, and at least one event was actually sent
		# try 14 attempts with 0.5 second delay for max 7 second total. Count the waiting events, dataset id 0, until we get the expected number
		if before is not None and total_events > 0:
			after = before + total_events
			for attempt in range(14):
				waiting = count_waiting(g.user['id'])
				if waiting is not None and waiting >= after:
					break
				time.sleep(0.5)
			analyzed = count_analyzed(g.user['id'])


		# Answer the page. If no files made it, then send errors with 400
		# otherwise, send the good file names and errors
		if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
			if not sent:
				return jsonify(error='\n'.join(errors)), 400
			return jsonify(filenames=sent, errors=errors, waiting=waiting, analyzed=analyzed)

		# No JavaScript, show the messages on the page and come back to it
		for error in errors:
			flash(error)

		if not sent:
			return redirect(url_for('dashboard.upload'))

		flash(f'Uploaded and processed {join_names(sent)}.')
		return redirect(url_for('dashboard.upload'))

	# counts for the your logs box. None means Elasticsearch could not be reached
	waiting = count_waiting(g.user['id'])
	analyzed = count_analyzed(g.user['id'])

	# Show the upload page
	return render_template(
		'upload.html',
		extensions=sorted(extensions),
		max_bytes=max_file_size,
		max_size=max_size,
		waiting=waiting,
		analyzed=analyzed,
	)

# Placeholder for analyze
@bp.route('/dashboard/analyze', methods=('POST',))
@login_required
def analyze():
	flash('Analysis is not available yet.')
	return redirect(url_for('dashboard.upload'))