from collections import defaultdict


# Events is the list of (event_id, event) pairs from fetch_events in elasticsearch.py
# returns (keys, matrix) which is one row of numbers for each (ip, minute) group
# column order of every row: [requests, errors, posts, distinct paths, distinct agents]
# EX: keys = [("192.168.10.185", "2020-03-04T18:46")]   matrix = [[6293, 6282, 16, 6170, 2]]
def build_features(events):

	# group each event as (ip, minute) so we can see the network activity over a minute timespan for each ip
	# defaultdict will make a new list for the ip if it doesn't exist
	groups = defaultdict(list)

	# go through every pair, unpack it
	for event_id, event in events:
		ip = event.get("client_ip")

		# if there is no client ip cause grok filter in Logstash couldn't parse, then continue
		if ip is None:
			continue

		# date, hour, minutes are in first 16 chars of the timestamp, slice it to get the value
		# EX: "2020-03-04T14:14:29.000Z"[:16]  gives  "2020-03-04T14:14"
		minute_start = event["@timestamp"][:16]

		# add to the group, new if it doesn't exist because its a defaultdict list
		# EX: groups[("10.0.0.5", "2020-03-04T14:14")].append((event_id, event))
		groups[(ip, minute_start)].append((event_id, event))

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