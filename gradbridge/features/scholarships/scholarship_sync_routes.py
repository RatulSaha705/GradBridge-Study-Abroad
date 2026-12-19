"""JSON routes for the two one-click tools on the admin catalog page.

The page's JavaScript calls "start" once, then "step" again and again.
Each step does one small job, so no request runs into Vercel's time limit.
"""

from flask import current_app, jsonify

from ...auth_utils import get_current_user, log_activity, role_required
from . import scholarships_bp
from .scholarship_discovery import run_step, start_run
from .scholarship_sync_service import start_sync, sync_step


# ------------------------------------------------------------ Find scholarships automatically

@scholarships_bp.route("/admin/discover/start", methods=["POST"])
@role_required("admin")
def admin_auto_start():
    admin = get_current_user()
    log_activity("scholarship_auto_discovery", admin["email"], "Started automatic scholarship search")
    return jsonify({"run_id": start_run(admin["email"])})


@scholarships_bp.route("/admin/discover/<run_id>/step", methods=["POST"])
@role_required("admin")
def admin_auto_step(run_id):
    try:
        result = run_step(run_id)
    except Exception:
        current_app.logger.exception("Scholarship discovery step failed")
        result = {"done": True, "wait": 0,
                  "message": "Stopped because of an unexpected error. Click the button again to continue."}
    if result["done"]:
        log_activity("scholarship_auto_discovery", get_current_user()["email"], result["message"][:120])
    return jsonify(result)


# ------------------------------------------------------------ Sync all published scholarships

@scholarships_bp.route("/admin/sync/start", methods=["POST"])
@role_required("admin")
def admin_sync_start():
    admin = get_current_user()
    run_id, total = start_sync(admin["email"])
    log_activity("scholarship_sync", admin["email"], f"Started sync of {total} published scholarships")
    return jsonify({"run_id": run_id, "total": total})


@scholarships_bp.route("/admin/sync/<run_id>/step", methods=["POST"])
@role_required("admin")
def admin_sync_step(run_id):
    try:
        result = sync_step(run_id)
    except Exception:
        current_app.logger.exception("Scholarship sync step failed")
        result = {"done": True, "wait": 0,
                  "message": "Sync stopped because of a server problem. Click Sync again to finish the rest."}
    if result["done"]:
        log_activity("scholarship_sync", get_current_user()["email"], result["message"][:120])
    return jsonify(result)
