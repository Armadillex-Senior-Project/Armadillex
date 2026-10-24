from flask import (
	Blueprint, render_template
)

# Blueprint named landing
bp = Blueprint('landing', __name__)

@bp.route('/')
def landing():
	return render_template('landing.html')