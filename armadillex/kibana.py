from flask import (
	Blueprint, redirect
)
from armadillex.auth import login_required

# Blueprint named kibana
bp = Blueprint('kibana', __name__)

@bp.route('/kibana')
@login_required
def kibana():
	return redirect("http://localhost:5601/app/dashboards")
