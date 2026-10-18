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

    #Reject uploads bigger than the max file size
    app.config['MAX_CONTENT_LENGTH'] = max_file_size

#  --------UPLOAD BUTTON SECTION -CHLOE-------- #
# note: C:\Users\chloe\logstash-9.5.4\bin\logstash.bat -f C:\Users\chloe\logstash-9.5.4\config\armadillex.conf
# to run logstash, but we need to install logstash first to get logstash url

UPLOAD_FOLDER = "uploads"
extensions = {"txt", "csv"}
max_file_size = 2* pow(1024,4)   # max size is 2TB, code for 2TB size.
logstash_url = "http://127.0.0.1:8080"   # not localhost: Windows tries IPv6 (::1) first, which adds ~2s to every request
logstash_timeout = 60            # seconds
max_retries = 3                  # variable retries +1
