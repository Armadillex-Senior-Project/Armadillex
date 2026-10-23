import os

# These settings are used by dashboard.py (upload checks)
UPLOAD_FOLDER = "uploads"        # instance/uploads: where uploaded log files are saved
extensions = {"txt", "csv", "log"}      # the only file types the upload accepts
max_file_size = 2 * pow(1024,3)   # max size is 2GB, code for 2GB size. For each file, not all files together

def init_app(app):
	#Create the uploads folder inside the instance folder if it does not exist
	app.config['UPLOAD_FOLDER'] = os.path.join(app.instance_path, UPLOAD_FOLDER)
	os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

	#No limit for the whole upload: max_file_size is for EACH file, and save_uploads in dashboard.py checks every file
	#(MAX_CONTENT_LENGTH can only limit all the files together, so it is turned off)
	app.config['MAX_CONTENT_LENGTH'] = None