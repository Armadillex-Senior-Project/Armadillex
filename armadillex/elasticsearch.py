# Everything the app does to talk to Elasticsearch

import os
import requests

elasticsearch_url = "https://localhost:9200"							# url for elasticsearch, uses localhost like the armadillex.conf output
index = "armadillex-logs"												# where security data is stored. Sync it with armadillex.conf output
es_home = os.environ.get("ES_HOME")										# get the environmental path for elasticsearch home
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