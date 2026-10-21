import functools

from flask import (
	Blueprint, flash, g, redirect, render_template, request, session, url_for
)
from werkzeug.security import check_password_hash, generate_password_hash
import os, time

from armadillex.db import get_db

#Blueprint named auth, name tells it where it is defined, and all urls associated with it start with /auth
bp = Blueprint('auth', __name__, url_prefix='/auth')

#Route for register, get and post methods. Associates url /register with register view function
#EX: flask receives request to /auth/register, calls register view and uses return value as reponse
@bp.route('/register', methods=('GET', 'POST'))
def register():
	# already logged in users go straight to their dashboard
	if g.user:
		return redirect(url_for('dashboard.home'))

	# user submitted info is post
	# request.form is a dict mapping form keys and values
	if request.method == 'POST':
		username = request.form['username']
		password = request.form['password']
		confirm_password = request.form['confirm_password']
		db = get_db()
		error = None

		# verify the username and password are not empty
		if not username:
			error = 'Username is required.'
		elif not password:
			error = 'Password is required.'
		elif password != confirm_password:
			error = 'Passwords do not match.'

		# take a SQL query with ? as placeholders and a tuple to replace the placeholders
		# escapes the values to avoid SQL injection attacks
		# takes the user info and tries to insert into the table, and on error due to them existing already, inform them
		if error is None:
			try:
				db.execute(
					"INSERT INTO user (username, password) VALUES (?, ?)",
					(username, generate_password_hash(password)),
				)
				db.commit()
			except db.IntegrityError:
				error = f"User {username} is already registered."
			else:
				return redirect(url_for("auth.login"))

		flash(error)

	return render_template('auth/register.html')

#Route for login, get and post methods. Fetch one result from the database, make sure the user password hash matches
@bp.route('/login', methods=('GET', 'POST'))
def login():
	# already logged in users go straight to their dashboard
	if g.user:
		return redirect(url_for('dashboard.home'))

	if request.method == 'POST':
		username = request.form['username']
		password = request.form['password']
		db = get_db()
		error = None
		
		# verify the username and password are not empty, and if not empty then query and verify existence and matching
		if not username:
			error = 'Username is required.'
		elif not password:
			error = 'Password is required.'
		else:
			user = db.execute(
				'SELECT * FROM user WHERE username = ?', (username,)
			).fetchone() 

			# verify the user exists and password hash is matching
			if user is None:
				error = 'Incorrect username or password.'
			elif not check_password_hash(user['password'], password):
				error = 'Incorrect username or password.'

		# clear the session, then take the id of the user found and put it into the session under user_id
		# the data is stored in a cookie that is sent to the browser, and browser sends itb ack on requests
		# Flask signs the data to avoid it being tampered with
		if error is None:
			session.clear()
			session['user_id'] = user['id']
			return redirect(url_for('dashboard.home'))

		flash(error)

	return render_template('auth/login.html')

# Runs before view functions, no matter which url. Checks if user id is stored in the session and get that user's data from the database
# then stores that user data on g.user
# Loads the logged in user for additional requests
@bp.before_app_request
def load_logged_in_user():
    user_id = session.get('user_id')

    if user_id is None:
        g.user = None
    else:
        g.user = get_db().execute(
            'SELECT * FROM user WHERE id = ?', (user_id,)
        ).fetchone()

# Logout for users, clears the session
@bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('landing.index'))

# Verifies the user is logged in. A wrapper to wrap the original view
# Checks the user is loaded in, then calls the original function and continues normally
def login_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            return redirect(url_for('auth.login'))

        return view(**kwargs)

    return wrapped_view