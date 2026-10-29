from collections import defaultdict


# Events is the list of (event_id, event) pairs from fetch_events in elasticsearch.py
def build_features(events):

	# group each event as (ip, minute) so we can see the network activity over a minute timespan for each ip
	# defaultdict will make a new list for the ip if it doesn't exist
	groups = defaultdict(list)

	# go through every pair, unpack it
	for event_id, event in events:
		ip = event.get("client_ip")

		if ip is None:
			continue

		# minutes are in first 16 chars of the timestamp, slice it to get the value
		# EX: "2020-03-04T14:14:29.000Z"[:16]  gives  "2020-03-04T14:14"
		minute_start = event["@timestamp"][:16]

		# add to the group, new if it doesn't exist because its a defaultdict list
		# EX: groups[("10.0.0.5", "2020-03-04T14:14")].append((event_id, event))
		groups[(ip, minute_start)].append((event_id, event))

	# temp check
	print(len(groups))

	return 1