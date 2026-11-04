# dashboard.py: the pages a logged in user sees after logging in
#
#   /dashboard            home()     	the dashboard page
#   /dashboard/upload     upload()    	File picker. POST validates and saves the files, sends each through Logstash into Elasticsearch 
#									  	(stamped with the user id and dataset 0, meaning not yet analyzed), then deletes the saved copy
#										It also shows the analyzed and waiting counts in the GET
#   /dashboard/analyze    analyze()   	Fetches the events for the user from Elasticsearch, then groups the events and builds a matrix for the IsolationForest model,
#										then it calls detect on the matrix and repeats until nothing is waiting, flags minutes that match the alerts rules, and saves the 
#										alerts once at the end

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
from armadillex.elasticsearch import count_waiting, count_analyzed, is_up, fetch_events, next_dataset_id, save_updates, save_alerts
from armadillex.analysis import group_events, build_features, detect, build_updates, hold_back_last_minute
from armadillex.alerts import build_alerts, find_alerts, apply_rules

# Blueprint named dashboard
bp = Blueprint('dashboard', __name__)
no_connection_es = "Elasticsearch is not running, does not have the correct certificate, password env, home env, or is still starting. Ensure Elasticsearch is running and try again."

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
			problem = no_connection_es
		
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


@bp.route('/dashboard/analyze', methods=('POST',))
@login_required
def analyze():
	user = g.user['id']

	dataset_id = next_dataset_id()
	if dataset_id is None:
		flash(no_connection_es)
		return redirect(url_for('dashboard.upload'))

	total_events = 0
	total_alerts = 0
	all_alerts_found = []

	while True:
		# get the oldest waiting events
		events = fetch_events(user)
		if events is None:
			flash(no_connection_es)
			return redirect(url_for('dashboard.upload'))

		if not events:
			break

		# calls and gets back a list of events that are not the last minute in the group of events
		events = hold_back_last_minute(events)

		# sort the events into IP, minute groups, turn each into a row of numbers for the mode, and run IsolationForest
		groups, skipped = group_events(events)
		keys, matrix = build_features(groups)
		results = detect(matrix)

		#update the results from the model to flag attack minutes the model did not catch
		results = apply_rules(keys, matrix, groups, results)

		# write the dataset ID and flags back onto the events in ELasticsearch
		updates = build_updates(dataset_id, groups, keys, matrix, results, skipped)
		saved = save_updates(updates)

		if saved is None:
			flash("The analysis was not completed entirely. Some events may have been analyzed, or Elasticsearch is not running.")
			return redirect(url_for('dashboard.upload'))

		# add the count from this round of analysis
		# finds the flagged minutes that match a category and adds them to a bucket for later
		total_events += saved
		all_alerts_found += find_alerts(keys, matrix, results, groups)

	if total_events == 0:
		flash("There were no events waiting for analysis.")
		return redirect(url_for('dashboard.upload'))

	# take the bucket of alerts and merge it into one, within 10 minute intervals
	alerts = build_alerts(user, dataset_id, all_alerts_found)
	total_alerts = save_alerts(alerts)
	if total_alerts is None:
		flash("Events were analyzed, but the alerts could not be saved.")
		return redirect(url_for('dashboard.upload'))
	
	remaining = count_waiting(user)
	if remaining is None:
		flash(f"Analyzed {total_events} events, {total_alerts} alerts. Could not reach Elasticsearch to check how many are still waiting.")
	else:
		flash(f"Analyzed {total_events} events, {total_alerts} alerts, {remaining} still waiting.")
	
	return redirect(url_for('dashboard.upload'))