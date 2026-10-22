import os

from flask import Flask


def create_app(test_config=None):
    # create and configure the app
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY='dev',
        DATABASE=os.path.join(app.instance_path, 'authentication.sqlite'),
    )

    if test_config is None:
        # load the instance config, if it exists, when not testing
        app.config.from_pyfile('config.py', silent=True)
    else:
        # load the test config if passed in
        app.config.from_mapping(test_config)

    # ensure the instance folder exists
    os.makedirs(app.instance_path, exist_ok=True)

    # import all from db.py and initialize using the app
    from . import db
    db.init_app(app)

    # import all from auth.py and register the blueprint auth
    from . import auth
    app.register_blueprint(auth.bp)

    # import all from landing.py and register the blueprint for the landing page
    from . import landing
    app.register_blueprint(landing.bp)

    # import all from dashboard.py and register the blueprint for the dashboard page
    from . import dashboard
    app.register_blueprint(dashboard.bp)

    # import all from about.py and register the blueprint for the about page
    from . import about
    app.register_blueprint(about.bp)

    from . import upload
    upload.init_app(app)

    from . import logstash
    logstash.init_app(app)

    return app