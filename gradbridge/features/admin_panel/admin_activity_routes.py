from flask import render_template
from ...auth_utils import role_required
from . import admin_panel_bp
from .admin_panel_db import get_recent_activity_logs


@admin_panel_bp.route("/activity")
@role_required("admin")
def activity_logs():
    logs = get_recent_activity_logs(limit=100)
    return render_template("admin_activity_logs.html", logs=logs)