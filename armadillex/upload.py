# Holds upload rules, validation, and saving

import os, time
from flask import request, g, current_app
from werkzeug.utils import secure_filename

UPLOAD_FOLDER = "uploads"        		# instance/uploads: where uploaded log files are saved
extensions = {"txt", "csv", "log"}      # the only file types the upload accepts
max_file_size = 2 * pow(1024,3)   		# max size is 2GB, code for 2GB size. For each file, not all files together

# Turns a number of bytes into readable text, EX: 2 * pow(1024, 4) becomes "2 TB"
def format_size(size):
	for unit in ('B', 'KB', 'MB', 'GB'):
		if size < 1024:
			return f'{size:g} {unit}'
		size /= 1024
	return f'{size:g} TB'

max_size = format_size(max_file_size)

# Joins file names for messages, EX: ['a.txt', 'b.txt', 'c.txt'] becomes "a.txt, b.txt, and c.txt"
def join_names(names):
	names = list(names)
	if len(names) <= 1:
		return ''.join(names)
	elif len(names) == 2:
		return ', '.join(names[:-1]) + ' and ' + names[-1]
	else:
		return ', '.join(names[:-1]) + ', and ' + names[-1]

def init_app(app):
	#Create the uploads folder inside the instance folder if it does not exist
	app.config['UPLOAD_FOLDER'] = os.path.join(app.instance_path, UPLOAD_FOLDER)
	os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

	#No limit for the whole upload: max_file_size is for EACH file, and save_uploads checks every file
	#(MAX_CONTENT_LENGTH can only limit all the files together, so it is turned off)
	app.config['MAX_CONTENT_LENGTH'] = None

# Checks each uploaded file and saves the accepted ones into the instance uploads folder
# Returns (errors, saved): a message for every rejected file, and (filename, saved path) for every saved file
# One bad file does not stop the others from being saved
def save_uploads():
	# getlist gives every file picked in the "logfile" input (one or many). Empty names mean nothing was picked
	files = [file for file in request.files.getlist('logfile') if file.filename]

	if not files:
		return ['Please choose a file to upload.'], []

	errors = []
	saved = []
	allowed = join_names('.' + ext for ext in sorted(extensions))  # EX: ".csv, .log, and .txt"
	# each file is checked on its own; "continue" skips a rejected file and moves on to the next one
	for index, file in enumerate(files):
		# secure_filename strips paths and unsafe characters from the name
		filename = secure_filename(file.filename)
		# the part after the last dot, EX: "System.Log.TXT" gives "txt"
		extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
		if extension not in extensions:
			errors.append(f'{file.filename} was rejected. Only {allowed} files are allowed.')
			continue

		# max_file_size is for each file. seek to the end to find the size, then go back to the start
		# (upload.js already skips files over the limit, so this catches uploads made without the page)
		file.stream.seek(0, os.SEEK_END)
		size = file.stream.tell()
		file.stream.seek(0)
		if size > max_file_size:
			errors.append(f'{file.filename} was rejected. It is larger than {max_size}, the max size for each file.')
			continue

		# .txt, .csv, and .log are plain text, so a null byte means a binary file was renamed to look like one
		# only the first 8 KB is checked, which is enough to catch renamed binaries without reading a huge file twice
		if b'\x00' in file.stream.read(8192):
			errors.append(f'{file.filename} was rejected. It is not a text file.')
			continue
		file.stream.seek(0)  # go back to the start so the whole file is saved

		# prefix with the user id, time and position so uploads never overwrite each other, even with the same name
		saved_name = f"{g.user['id']}_{int(time.time())}_{index}_{filename}"
		path = os.path.join(current_app.config['UPLOAD_FOLDER'], saved_name)
		file.save(path)
		saved.append((filename, path))

	return errors, saved