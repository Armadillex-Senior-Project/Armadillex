from flask import (
	Blueprint, redirect
)

# Blueprint named kibana
bp = Blueprint('kibana', __name__)

@bp.route('/kibana')
def kibana():
	return redirect("http://localhost:5601/app/r/s/Ym0z2")
