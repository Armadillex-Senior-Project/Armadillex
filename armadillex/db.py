import sqlite3
from datetime import datetime

import click
#g is a special object in flask
from flask import current_app, g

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

    #Add the upload and log event tables to databases made before they existed
    #runs every time the app starts, so nobody has to run init-db (which would delete the users) to get the new tables
    #app_context is needed because get_db uses current_app and g, which only exist inside a context
    with app.app_context():
        init_log_tables(get_db())
