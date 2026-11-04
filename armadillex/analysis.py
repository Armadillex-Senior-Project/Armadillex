from collections import defaultdict
from sklearn.ensemble import IsolationForest
from armadillex.elasticsearch import max_events
from armadillex.alerts import categorize

# Data shapes
# events:  [(event_id, event_dict), ...]                      from fetch_events
# groups:  {(ip, minute): [(event_id, event_dict), ...]}      from group_events
# skipped: [event_id, ...]                                    events with no client_ip
# keys:    [(ip, minute), ...]                                one per folder
# matrix:  [[requests, errors, posts, paths, agents], ...]    one row per folder


contamination = 0.008				# expected rate of anomalies for the scikit model
random_seed = 42					# recommended random number from scikit for the random state


# Events is the list of (event_id, event) pairs from fetch_events in elasticsearch.py
# sorts the events into folders, one folder for each (ip, minute), and sets aside the events with no ip
# EX: groups = {("192.168.10.185", "2020-03-04T18:46"): [("rk_hh...", {event}), ...]}   skipped = ["ab12...", ...]
def group_events(events):
	# group each event as (ip, minute) so we can see the network activity over a minute timespan for each ip
	# defaultdict will make a new list for the ip if it doesn't exist
	groups = defaultdict(list)

	# holds the skipped events that had no ip address
	skipped = []

	# go through every pair, unpack it
	for event_id, event in events:
		ip = event.get("client_ip")

		# if there is no client ip cause grok filter in Logstash couldn't parse, then add it to skipped and continue
		if ip is None:
			skipped.append(event_id)
			continue

		# date, hour, minutes are in first 16 chars of the timestamp, slice it to get the value
		# EX: "2020-03-04T14:14:29.000Z"[:16]  gives  "2020-03-04T14:14"
		minute_start = event["@timestamp"][:16]

		# add to the group, new if it doesn't exist because its a defaultdict list
		# EX: groups[("10.0.0.5", "2020-03-04T14:14")].append((event_id, event))
		groups[(ip, minute_start)].append((event_id, event))

	return groups, skipped

# groups is the dictionary of folders from group_events
# turns each folder into one row of numbers for the model in key, matrix to label the folders of the matrix
# EX: keys = [("192.168.10.185", "2020-03-04T18:46")]   matrix = [[6293, 6282, 16, 6170, 2]]
def build_features(groups):
	keys = []			# the labels, one per folder [("192.168.10.185", "2020-03-04T18:46"), ...]
	matrix = []			# the numbers, one list per folder [[6293, 6282, 16, 6170, 2], ...]

	# go through each folder and its list of pairs
	for key, group in groups.items():

		# variables to count for giving to the isolationforest model later
		requests = len(group)
		errors = 0
		posts = 0
		paths = set()				# for the paths and agents, use a set so we get the different ones with no repeats
		agents = set()

		# iterate through the folder, get the status, count errors from status, get posts, add the path and agent to the sets
		for event_id, event in group:
			# if there is not status, set 0 so it is not counted as an error
			status = event.get("status", 0)
			if status >= 400:
				errors += 1
			if event.get("method") == "POST":
				posts += 1
			paths.add(event.get("path"))
			agents.add(event.get("agent"))

		# make a row that is a list for the isolationforest model later
		row = [requests, errors, posts, len(paths), len(agents)]

		# add the key and row to the lists so we can keep them matched
		keys.append(key)
		matrix.append(row)

	return keys, matrix

# detects if an event is anomaly and its anomaly score using IsolationForest
def detect(matrix):
	# check for empty matrix or no matrix
	if not matrix:
		return []

	# build the model with the contamination and seed
	model = IsolationForest(contamination=contamination, random_state=random_seed)

	# fit will build a forest of random cutting trees. 100 trees by default, using a random sample of rows from the matrix
	# picks a random column, like "errors", picks a point between the smallest and largest value, groups them left and right, then repeats
	flags = model.fit_predict(matrix)
	anomaly_scores = model.score_samples(matrix)

	results = []

	# go through each flag (-1 or 1) and anomaly score (ex: -0.35) and append it to the results
	# if it is -1, then it is True that it is an anomaly, and it sends True
	for flag, anomaly_score in zip(flags, anomaly_scores):
		results.append((bool(flag == -1), float(anomaly_score)))

	return results

# creates a list of each event with its id and the updated fields to add
def build_updates(dataset_id, groups, keys, matrix, results, skipped):
	updates = []

	# go through each folder, where the folder is the keys containing the ip and minute
	for i, key in enumerate(keys):
		# get the anomaly flag and anomaly score
		is_anomaly, anomaly_score = results[i]
		categories = categorize(matrix[i], groups[key])

		# in the folder for each group, go through each event and using the id, add these flags to the updates list
		for event_id, event in groups[key]:
			fields = {"dataset_id": dataset_id, "anomaly": is_anomaly, "anomaly_score": anomaly_score}
			if categories:
				fields["category"] = categories
			updates.append((event_id, fields))

	# for events that were skipped in analyzation, mark them as unparsed and not an anomaly
	for event_id in skipped:
		updates.append((event_id, {"dataset_id": dataset_id, "anomaly": False, "unparsed": True}))

	# EX: [("rk_hh...", {"dataset_id": 7, "anomaly": True, "anomaly_score": -0.85}), ("ab12...", {"dataset_id": 7, "anomaly": False, "unparsed": True})]
	return updates

# Returns a list of events that are not the last minute in a batch of 10,000 events so a minute is not split between batches
def hold_back_last_minute(events):
	# if the batch is less than 10,000, the limit, then return the events for analysis
	if len(events) < max_events:
		return events

	# go to the last event, get the dictionary in index 1, get the timestamp from it and slice it
	# EX: "2020-03-04T18:46:30.000Z"[:16] gives "2020-03-04T18:46"
	last_minute = events[-1][1]["@timestamp"][:16]

	keep = []
	for event_id, event in events:
		if event["@timestamp"][:16] != last_minute:
			keep.append((event_id, event))

	if not keep:
		return events

	return keep

