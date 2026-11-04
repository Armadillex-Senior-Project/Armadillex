from datetime import datetime

login_words = ["login", "signin"]				# the words that count as a login request
command_markers = ["?cmd=", "&cmd="]			# the commands for someone trying to use webshell commands
scan_errors = 10								# the number of errors logged per minute that meet the threshold of an attack
scan_paths = 50									# the number of paths scanned per minute that meet the threshold of an attack
guess_login_posts = 10							# the number of login guesses per minute that meet the threshold of an attack

webshell_attack = "Webshell Activity"
password_attack = "Password Guessing"
scanning_attack = "Web Scanning"
severity_by_category = {						# how serious an alert is
	webshell_attack: "Critical",
	password_attack: "High",
	scanning_attack: "Medium",
}

time_format = "%Y-%m-%dT%H:%M"					# EX: a format for "2020-03-04T18:50"
merge_gap_minutes = 10							# minutes apart before two flagged minutes become separate alerts

# Counts the number of POST requests in one group that try to go to a login page
def count_login_posts(group):
	count = 0

	for event_id, event in group:
		method = event.get("method", "")
		path = event.get("path", "")

		if method == "POST":
			for word in login_words:
				if word in path.lower():
					count += 1
					break

	return count

# Returns true if it finds a webshell command in any request in the group in its path
def has_command_request(group):
	for event_id, event in group:
		path = event.get("path", "")

		for marker in command_markers:
			if marker in path.lower():
				return True

	return False

# Returns every kind of alert a group can match
def categorize(row, group):
	requests, errors, posts, paths, agents = row

	categories = []

	if has_command_request(group):
		categories.append(webshell_attack)
	if count_login_posts(group) >= guess_login_posts:
		categories.append(password_attack)
	if errors >= scan_errors and paths >= scan_paths:
		categories.append(scanning_attack)

	return categories

# Returns the severity for a category
def severity(category):
	return severity_by_category.get(category, "Unknown")

# Returns how many minutes the later minute is than the earlier minute
def minutes_between(earlier, later):
	first = datetime.strptime(earlier, time_format)
	second = datetime.strptime(later, time_format)

	difference = second - first

	return difference.total_seconds() / 60

# Finds every flagged minute that matches an attack category and returns one item per category
def find_alerts(keys, matrix, results, groups):
	found = []

	# get the index and key(ip, minute)
	for i, key in enumerate(keys):
		# unpack the results EX: (True, -0.35)
		is_anomaly, anomaly_score = results[i]

		if not is_anomaly:
			continue

		# categorize needs the row and group
		categories = categorize(matrix[i], groups[key])

		ip, minute = key

		for category in categories:
			found.append({
				"client_ip": ip,
				"minute": minute,
				"category": category,
				"matching_requests": count_matching(category, matrix[i], groups[key]),
				"anomaly_score": anomaly_score,
			})

	return found

# Returns the actual minute value from the dictionary
# EX: {"minute": "2020-03-04T18:50"} gives "2020-03-04T18:50"
def minute_of(item):
	return item["minute"]

# Returns the number of requests in a group that contain a command marker
# EX: group with paths "/a.php?cmd=ls", "/index.html", "/b.php?cmd=id" -> 2
def count_command_requests(group):
	count = 0
	for event_id, event in group:
		path = event.get("path", "")
		for marker in command_markers:
			if marker in path.lower():
				count += 1
				break
	return count

# Returns how many requests in this minute back up this category
# EX: count_matching("Password Guessing", row, group) -> 48
def count_matching(category, row, group):
	requests, errors, posts, paths, agents = row
	if category == webshell_attack:
		return count_command_requests(group)
	if category == password_attack:
		return count_login_posts(group)
	return errors

# Returns a list of the alerts grouped up and merged to prevent duplicates
def merge_alerts(found):
	# oldest minute first
	found.sort(key=minute_of)

	# EX: {("1.2.3.4", "Web Scanning"): the alert being built}
	# the ip and the category
	open_alerts = {}
	merged = []

	# get the ip and category of alert
	for item in found:
		alert_key = (item["client_ip"], item["category"])
		current = open_alerts.get(alert_key)

		# if the current alert exists and the gap of minutes is less than 10, merge them together
		if current is not None and minutes_between(current["last_seen"], item["minute"]) <= merge_gap_minutes:
			current["last_seen"] = item["minute"]
			current["flagged_minutes"] += 1
			current["matching_requests"] += item["matching_requests"]
			current["anomaly_score"] = min(current["anomaly_score"], item["anomaly_score"])
		# if the current alert does not exist, create it
		else:
			current = {
				"client_ip": item["client_ip"],
				"category": item["category"],
				"severity": severity(item["category"]),
				"first_seen": item["minute"],
				"last_seen": item["minute"],
				"flagged_minutes": 1,
				"matching_requests": item["matching_requests"],
				"anomaly_score": item["anomaly_score"],
			}
			open_alerts[alert_key] = current
			merged.append(current)

	return merged


# return the merged alerts with the user id and dataset id
def build_alerts(user_id, dataset_id, found):
	alerts = merge_alerts(found)

	for alert in alerts:
		alert["user_id"] = user_id
		alert["dataset_id"] = dataset_id

	return alerts

# Returns a list of minutes that got their anomaly flag changed to true based on them meeting the categorize requirements
# EX: results [(False, -0.52)] becomes [(True, -0.52)] for a minute with a ?cmd= request
def apply_rules(keys, matrix, groups, results):
	updated = []
	for key, row, result in zip(keys, matrix, results):
		is_anomaly, anomaly_score = result

		if categorize(row, groups[key]):
			is_anomaly = True

		updated.append((is_anomaly, anomaly_score))

	return updated