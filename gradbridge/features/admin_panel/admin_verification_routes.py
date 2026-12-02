from flask import render_template, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity
from . import admin_panel_bp
from .admin_panel_db import get_pending_verifications, set_user_verified


@admin_panel_bp.route("/verifications")
@role_required("admin")
def verification_queue():
    pending = get_pending_verifications()
    return render_template("admin_verification_queue.html", pending_users=pending)


@admin_panel_bp.route("/verifications/<user_id>/approve", methods=["POST"])
@role_required("admin")
def approve_verification(user_id):
    admin = get_current_user()
    updated = set_user_verified(user_id, True)
    if updated:
        log_activity("admin_verified_user", admin["email"], updated["email"])
        flash(f"Verified {updated['name']} ({updated['role']}).", "success")
    return redirect(url_for("admin_panel.verification_queue"))