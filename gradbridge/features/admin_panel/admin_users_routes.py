from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity
from . import admin_panel_bp
from .admin_panel_db import get_all_users, set_user_active, set_user_role

VALID_ROLES = {"student", "professor", "mentor", "admin"}


@admin_panel_bp.route("/users")
@role_required("admin")
def user_management():
    users = get_all_users()
    return render_template("admin_user_management.html", users=users, current_admin=get_current_user())


@admin_panel_bp.route("/users/<user_id>/toggle-active", methods=["POST"])
@role_required("admin")
def toggle_user_active(user_id):
    admin = get_current_user()
    if str(admin["_id"]) == user_id:
        flash("You cannot deactivate your own admin account.", "error")
        return redirect(url_for("admin_panel.user_management"))

    new_status = request.form.get("is_active") == "true"
    updated = set_user_active(user_id, new_status)
    if updated:
        action = "admin_activated_user" if new_status else "admin_deactivated_user"
        log_activity(action, admin["email"], updated["email"])
        flash(f"Updated account status for {updated['email']}.", "success")
    return redirect(url_for("admin_panel.user_management"))


@admin_panel_bp.route("/users/<user_id>/role", methods=["POST"])
@role_required("admin")
def update_user_role(user_id):
    admin = get_current_user()
    new_role = request.form.get("role", "").strip().lower()
    if str(admin["_id"]) == user_id:
        flash("You cannot change your own role.", "error")
        return redirect(url_for("admin_panel.user_management"))
    if new_role not in VALID_ROLES:
        flash("Invalid role.", "error")
        return redirect(url_for("admin_panel.user_management"))

    updated = set_user_role(user_id, new_role)
    if updated:
        log_activity("admin_changed_role", admin["email"], f"{updated['email']} -> {new_role}")
        flash(f"Updated role for {updated['email']} to {new_role}.", "success")
    return redirect(url_for("admin_panel.user_management"))