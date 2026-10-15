from flask import (
	Blueprint, render_template
)

from armadillex.auth import login_required

# Blueprint named dashboard
bp = Blueprint('dashboard', __name__)


@bp.route('/dashboard')
@login_required
def home():
	return render_template('dashboard.html')