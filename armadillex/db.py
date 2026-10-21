import sqlite3
from datetime import datetime

import click
#g is a special object in flask
from flask import current_app, g
import os, time, requests
from werkzeug.utils import secure_filename

#Get the database connection, open it
def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(
            current_app.config['DATABASE'],
            #look at the declared types of columns in the database and use those types to convert them when retrieved
            detect_types=sqlite3.PARSE_DECLTYPES
        )
        #row factory tells it what format should the rows be in
        #allows accessing by column name in the row. EX of old compared to new: row[0] = 1, row[1] = myname, but now it is row["id"] = 1, row["username"] = myname
        g.db.row_factory = sqlite3.Row

    return g.db

#Close the database connection, or do nothing if it does not exist
def close_db(e=None):
    #take db out of g and return the value, the database connection. None is default if it doesn't exist
    db = g.pop('db', None)

    if db is not None:
        db.close()

#Create the database. Open the connection
def init_db():
    db = get_db()

	# open a file relative to armadillex package. authschema is the instructions for the database tables
    with current_app.open_resource('authschema.sql') as f:
        db.executescript(f.read().decode('utf8'))

    # clear the uploads and log events too, since they belong to the users that were just removed
    # log_event is dropped first because its rows point at upload rows
    db.executescript('DROP TABLE IF EXISTS log_event; DROP TABLE IF EXISTS upload;')
    init_log_tables(db)

#Create the upload and log event tables if they do not exist yet. logschema only adds missing tables, so users are kept
#upload: one row per uploaded file. log_event: one row per line Logstash analyzed (see logschema.sql)
def init_log_tables(db):
    with current_app.open_resource('logschema.sql') as f:
        db.executescript(f.read().decode('utf8'))

#Make a command line command that calls init_db
@click.command('init-db')
def init_db_command():
    """Clear the existing data and create new tables."""
    init_db()
    click.echo('Initialized the database.')

#Interprety timestamp values in the database
sqlite3.register_converter(
    "timestamp", lambda v: datetime.fromisoformat(v.decode())
)

#Close the database when the app is done
#Register the command with the app
def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)

    #Create the uploads folder inside the instance folder if it does not exist
    app.config['UPLOAD_FOLDER'] = os.path.join(app.instance_path, UPLOAD_FOLDER)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    #Create the folder Logstash writes analyzed events into (the output in logstash/armadillex.conf points here)
    app.config['RESULTS_FOLDER'] = os.path.join(app.instance_path, RESULTS_FOLDER)
    os.makedirs(app.config['RESULTS_FOLDER'], exist_ok=True)

    #No limit for the whole upload: max_file_size is for EACH file, and save_uploads in dashboard.py checks every file
    #(MAX_CONTENT_LENGTH can only limit all the files together, so it is turned off)
    app.config['MAX_CONTENT_LENGTH'] = None

    #Add the upload and log event tables to databases made before they existed
    #runs every time the app starts, so nobody has to run init-db (which would delete the users) to get the new tables
    #app_context is needed because get_db uses current_app and g, which only exist inside a context
    with app.app_context():
        init_log_tables(get_db())

#  --------UPLOAD BUTTON SECTION -CHLOE-------- #
# note: C:\logstash\logstash-9.5.5\bin\logstash.bat to run logstash (9.5.5). pipelines.yml points it at logstash\armadillex.conf
# Logstash must be running for the Analyze button to send logs to logstash_url
# These settings are used by dashboard.py (upload checks) and logstash.py (talking to Logstash), so they are kept in one place

UPLOAD_FOLDER = "uploads"        # instance/uploads: where uploaded log files are saved
RESULTS_FOLDER = "analyzed"      # instance/analyzed: where Logstash writes the analyzed events for the app to read back
extensions = {"txt", "csv"}      # the only file types the upload accepts
max_file_size = 2* pow(1024,3)   # max size is 2GB, code for 2GB size. For each file, not all files together
logstash_url = "http://127.0.0.1:8080"   # not localhost: Windows tries IPv6 (::1) first, which adds ~2s to every request
logstash_timeout = 60            # seconds
logstash_status_timeout = 2      # seconds to wait when checking if Logstash is up (is_ready)
logstash_api_port = 9600         # Logstash's own monitoring port: open whenever Logstash runs, whichever pipeline it runs
max_retries = 3                  # variable retries +1
results_timeout = 30             # seconds to wait for Logstash to write more analyzed events before giving up
