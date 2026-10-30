# Everything the app does to talk to Elasticsearch

import os
import requests
import json

elasticsearch_url = "https://localhost:9200"							# url for Elasticsearch, uses localhost like the armadillex.conf output
index = "armadillex-logs"												# where security data is stored. Sync it with armadillex.conf output
alerts_index = "armadillex-alerts"										# a second index for the alerts
es_home = os.environ.get("ES_HOME")										# get the environmental path for Elasticsearch home
max_events = 10000														# Elasticsearch's search returns at most 10,000 hits per request
fetch_timeout = 30														# timeout for the events search
chunk_size = 5000														# updates per request



# certificate the curl commands use with --cacert
if es_home:
	ca_cert = os.path.join(es_home, "config", "certs", "http_ca.crt")
else:
	ca_cert = None
password = os.environ.get("ES_PASSWORD")								# elastic user's password
timeout = 5																# seconds to wait before giving up

# Checks if Elasticsearch is up and returns True or False
def is_up():
	# Certificate or password is missing, so setup was not finished
	if not password or not ca_cert:
		return False

	try:
		response = requests.get(elasticsearch_url, auth=("elastic", password), verify=ca_cert, timeout=timeout)
		# ok means a success code (200). A wrong password is (401),
		return response.ok
	except requests.RequestException:
		# no answer at all, Elasticsearch is not running or took longer than the timeout
		return False

# Send a query to Elasticsearch's _count and returns the number of matching events (1 log can have 240 events)
# returns None if the count could not be done (Elasticsearch down, missing setup, error answer)
def count_events(query):
	if not password or not ca_cert:
		return None

	try:
		# https://localhost:9200/<index name>/_count
		response = requests.post(elasticsearch_url + "/" + index + "/_count", json=query, auth=("elastic", password), verify=ca_cert, timeout=timeout)
		if not response.ok:
			return None
		else:
			# turn the response into a json and extract count
			return response.json()["count"]
	except requests.RequestException:
		return None

# Counts the logs of one user that are waiting for analysis (dataset_id 0)
# Bool means combine several conditions, filter means all must be true, and then what you want to search for
def count_waiting(user_id):
	query = {
		"query": {
			"bool": {
				"filter": [
					{"term": {"user_id": user_id}}, 
					{"term": {"dataset_id": 0}}
				]
			}
		}
	}
	return count_events(query)

# Counts the events of one user that have been analyzed (dataset_id is not 0)
# must not is equivalent to saying as not equal
def count_analyzed(user_id):
	query = {
		"query": {
			"bool": {
				"filter": [
					{"term": {"user_id": user_id}}
				],
				"must_not": [
					{"term": {"dataset_id": 0}}
				]
			}
		}
	}
	return count_events(query)

# Gets the events of one user that are waiting for analysis (dataset_id 0) based on oldest first
# Gives back a list of (event_id, event) pairs, or None if it could not happen
def fetch_events(user_id):
	# Certificate or password is missing, so setup was not finished
	if not password or not ca_cert:
		return None

	# query to get all of the events waiting to be analyzed, based on the user id and dataset id of 0
	# oldest first, so each pass takes the next oldest events
	query = {
		"size": max_events,
		"sort": [{"@timestamp": "asc"}],
		"query": {
			"bool": {
				"filter": [
					{"term": {"user_id": user_id}},
					{"term": {"dataset_id": 0}}
				]
			}
		}
	}

	try:
		# https://localhost:9200/<index name>/_search
		response = requests.post(elasticsearch_url + "/" + index + "/_search", json=query, auth=("elastic", password), verify=ca_cert, timeout=fetch_timeout)
		if not response.ok:
			return None

		# EX: every hit looks like {"_id": "abc123imanId", "_source": {all the event stuff}}
		# each hit is a dictionary with two keys, the id and source, where the source value is the extracted fields based on logstash config
		results = response.json()["hits"]["hits"]
		events = []
		for hit in results:
			# EX: [("abc123imanId", {"client_ip": "192...."}), (another pair here)]
			events.append((hit["_id"], hit["_source"]))
		return events
	except requests.RequestException:
		return None

def next_dataset_id():
	if not password or not ca_cert:
		return None

	query = {
		"size": 0,
		"aggs": {
			"max_dataset_id" : { "max": { "field": "dataset_id" } }
		}
	}

	try:
		# https://localhost:9200/<index name>/_search
		response = requests.post(elasticsearch_url + "/" + index + "/_search", json=query, auth=("elastic", password), verify=ca_cert, timeout=fetch_timeout)
		if not response.ok:
			return None

		highest_dataset_id = response.json()["aggregations"]["max_dataset_id"]["value"]

		if highest_dataset_id is None:
			return 1
		else:
			return (int(highest_dataset_id) + 1)
	except requests.RequestException:
		return None

# sends a bulk request to elasticsearch to store the updated fields for all the events
def save_updates(updates):
	# Certificate or password is missing, so setup was not finished
	if not password or not ca_cert:
		return None

	saved = 0

	# iterates in chunks, starting at 0 to 5000, then 5000 to 10000 and beyond
	for start in range(0, len(updates), chunk_size):
		chunk = updates[start : start + chunk_size]

		lines = []

		# bulk requests need the update and which event it is, and then doc with a dictionary, both in string format
		for event_id, fields in chunk:
			lines.append(json.dumps({"update": {"_id": event_id}}))
			lines.append(json.dumps({"doc": fields}))
		body = "\n".join(lines) + "\n"

		try:
			# send the request to elasticsearch saying to read the body line by line (ndjson means one json object per line) and make the changes visible immediately
			# https://localhost:9200/<index name>/_bulk
			response = requests.post(elasticsearch_url + "/" + index + "/_bulk", data=body, 
			                         headers={"Content-Type": "application/x-ndjson"}, params={"refresh": "true"}, 
									 auth=("elastic", password), verify=ca_cert, timeout=fetch_timeout)
			if not response.ok:
				return None
			if response.json()["errors"]:
				return None
		except requests.RequestException:
			return None

		saved += len(chunk)

	return saved

# sends a bulk request to Elasticsearch to create a new document for each alert
def save_alerts(alerts):
	# Certificate or password is missing, so setup was not finished
	if not password or not ca_cert:
		return None

	if not alerts:
		return 0

	lines = []
	for alert in alerts:
		lines.append(json.dumps({"index": {}}))
		lines.append(json.dumps(alert))
	body = "\n".join(lines) + "\n"

	try:
		# send the request to elasticsearch saying to read the body line by line (ndjson means one json object per line) and make the changes visible immediately
		# https://localhost:9200/<index name>/_bulk
		response = requests.post(elasticsearch_url + "/" + alerts_index + "/_bulk", data=body, 
									headers={"Content-Type": "application/x-ndjson"}, params={"refresh": "true"}, 
									auth=("elastic", password), verify=ca_cert, timeout=fetch_timeout)
		if not response.ok:
			return None
		if response.json()["errors"]:
			return None
	except requests.RequestException:
		return None

	return len(alerts)