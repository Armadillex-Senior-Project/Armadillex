import csv, time

import requests

from armadillex.db import logstash_url, logstash_timeout, max_retries

# How many lines are sent to Logstash in one request
batch_size = 500


class LogstashError(Exception):
	pass


# Reads a saved .txt or .csv file and sends it to Logstash in batches
# Each line of a .txt file becomes one event with the line in "message"
# Each row of a .csv file becomes one event with its columns under "csv", using the header row as names
# Returns how many events were sent, or raises LogstashError if Logstash could not take them
def forward_file(path, filename, uploaded_by):
	sent = 0
	batch = []
	try:
		for event in read_events(path, filename):
			event.update(file=filename, uploaded_by=uploaded_by)
			batch.append(event)
			if len(batch) == batch_size:
				send_batch(batch)
				sent += len(batch)
				batch = []
		if batch:
			send_batch(batch)
			sent += len(batch)
	except LogstashError as error:
		if sent:
			raise LogstashError(f'{error} (after {sent} lines were sent)')
		raise
	return sent

# Yields one event per line (.txt) or row (.csv). utf-8-sig drops the byte order mark Excel adds to CSV files
def read_events(path, filename):
	with open(path, newline='', encoding='utf-8-sig', errors='replace') as f:
		if filename.lower().endswith('.csv'):
			reader = csv.DictReader(f)
			for row in reader:
				yield {'line_number': reader.line_num, 'csv': row}
		else:
			for line_number, line in enumerate(f, start=1):
				line = line.rstrip('\r\n')
				if line.strip():
					yield {'line_number': line_number, 'message': line}

# Sends one batch to the Logstash http input. A JSON array becomes one Logstash event per item
# Tries max_retries more times when Logstash is unreachable, too slow, or busy (5xx / 429), waiting a little longer each time
def send_batch(events):
	error = None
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

		if attempt < max_retries:
			time.sleep(attempt + 1)

	raise LogstashError(error)
