# logstash.py: everything the app does to talk to Logstash
#
# How a log gets analyzed (the Analyze button in dashboard.py calls these in order):
#   1. is_ready()      checks that Logstash is running before anything is sent
#   2. forward_file()  reads the uploaded file (read_events) and POSTs its lines to Logstash in batches (send_batch)
#   3. Logstash runs logstash/armadillex.conf: it breaks each line into level, priority, time, source, event ID, etc.
#      and writes the results to instance/analyzed/<analysis_id>.ndjson

# Logstash's http input listens on logstash_url (127.0.0.1:8080)

import csv, socket, time
from urllib.parse import urlparse

import requests

logstash_url = "http://127.0.0.1:8080"   # not localhost: Windows tries IPv6 (::1) first, which adds ~2s to every request
logstash_timeout = 60            # seconds
logstash_status_timeout = 2      # seconds to wait when checking if Logstash is up (is_ready)
max_retries = 3

# How many lines are sent to Logstash in one request
# sending lines in groups is much faster than one request per line, and keeps each request small
batch_size = 500


# Raised for anything that stops a file from getting through Logstash (not running, too slow, error answer)
# dashboard.py catches it and shows the message to the user instead of crashing the page
class LogstashError(Exception):
	pass

# Checks if the Logstash http input is accepting connections
# opens and closes a connection without sending a request
# Returns True if Logstash is up, False if nothing is listening (Logstash is not started yet or still starting)
def is_ready():
	url = urlparse(logstash_url)
	try:
		with socket.create_connection((url.hostname, url.port or 80), timeout=logstash_status_timeout):
			return True
	except OSError:
		return False

# commenting out for now because not necessary at the moment, could be used later
#logstash_api_port = 9600         # Logstash's own monitoring port: open whenever Logstash runs, whichever pipeline it runs
# Checks if Logstash itself is running, even if it is not running the Armadillex pipeline
# Used when is_ready() is False to tell "Logstash is not started" apart from "Logstash was started with the wrong
# pipeline" (EX: logstash.bat -f my-pipeline.conf), since only the Armadillex pipeline listens on logstash_url
#def is_running():
#	try:
#		with socket.create_connection((urlparse(logstash_url).hostname, logstash_api_port), timeout=logstash_status_timeout):
#			return True
#	except OSError:
#		return False


# Reads a saved .txt or .csv file and sends it to Logstash in batches
# Each line of a .txt file becomes one event with the line in "message"
# Each row of a .csv file (or Event Viewer .txt export) becomes one event with its columns under "csv", using the header row as names
# fields (EX: upload_id, analysis_id) are added to every event so Logstash can tell which analysis it belongs to
# Returns how many events were sent, or raises LogstashError if Logstash could not take them
def forward_file(path, filename, uploaded_by, **fields):
	sent = 0
	batch = []
	try:
		# read_events gives one line at a time, so even a huge file never has to fit in memory
		for event in read_events(path, filename):
			# label every event with where it came from
			event.update(file=filename, uploaded_by=uploaded_by, **fields)
			batch.append(event)
			# a full batch is sent right away, then a new batch is started
			if len(batch) == batch_size:
				send_batch(batch)
				sent += len(batch)
				batch = []
		# send the last batch, which has fewer than batch_size lines
		if batch:
			send_batch(batch)
			sent += len(batch)
	except LogstashError as error:
		# say how far it got, so the user knows part of the file was already sent
		if sent:
			raise LogstashError(f'{error} (after {sent} lines were sent)')
		raise
	return sent

# Yields one event per line (.txt) or row (.csv). utf-8-sig drops the byte order mark Excel adds to CSV files
# "yield" hands back one event at a time instead of building a list of the whole file
# errors='replace' turns any bytes that are not valid text into a placeholder instead of stopping the upload
def read_events(path, filename):
	with open(path, newline='', encoding='utf-8-sig', errors='replace') as f:
		if filename.lower().endswith('.csv'):
			yield from read_rows(csv.DictReader(f, restkey='extra'))
			return

		# Event Viewer "Save as Text (Tab delimited)" is a table like a .csv, and a description can span several lines
		# its first line is the header "Level<tab>Date and Time<tab>Source<tab>Event ID<tab>Task Category"
		is_event_viewer = '\tDate and Time\t' in f.readline()
		f.seek(0)  # go back to the start, since readline() above used up the header line
		if is_event_viewer:
			yield from read_rows(csv.DictReader(f, delimiter='\t', restkey='extra'))
		else:
			# any other text file: every line that is not blank becomes one event
			for line_number, line in enumerate(f, start=1):
				line = line.rstrip('\r\n')
				if line.strip():
					yield {'line_number': line_number, 'message': line}

# Turns each table row into an event. DictReader uses the header row as names, EX: row["Event ID"] = "4625"
# Event Viewer leaves the description column without a header name, so restkey puts it under "extra"
# reader.line_num is the line the row ended on, so it can be shown to the user as the line number
def read_rows(reader):
	for row in reader:
		yield {'line_number': reader.line_num, 'csv': row}

# Sends one batch to the Logstash http input. A JSON array becomes one Logstash event per item
# Tries max_retries more times when Logstash is unreachable, too slow, or busy (5xx / 429), waiting a little longer each time
def send_batch(events):
	error = None
	# attempt 0 is the first try, then up to max_retries more
	for attempt in range(max_retries + 1):
		try:
			response = requests.post(logstash_url, json=events, timeout=logstash_timeout)
		except requests.ConnectionError:
			error = f'could not connect to Logstash at {logstash_url}. Is Logstash running?'
		except requests.Timeout:
			error = f'Logstash did not answer within {logstash_timeout} seconds'
		else:
			if response.ok:
				return
			error = f'Logstash answered with error {response.status_code}'
			# other 4xx errors mean the request itself is wrong, so trying again will not help
			if response.status_code < 500 and response.status_code != 429:
				break

		# wait 1s, then 2s, then 3s before trying again, giving Logstash time to recover
		if attempt < max_retries:
			time.sleep(attempt + 1)

	# every try failed, so report the last reason
	raise LogstashError(error)