from flask import (
    render_template,
    redirect,
    url_for,
    flash,
    request,
    jsonify,
    abort,
)
from ...auth_utils import (
    role_required,
    get_current_user,
    log_activity,
    login_required,
)
from . import notifications_bp
from .notifications_db import (
    get_notification_prefs,
    set_notification_prefs,
    get_notifications,
    mark_notifications_read,
    dismiss_notification,
    get_unread_notification_count,
)
from .brevo_digest import send_digest_for_today


@notifications_bp.route("/preferences", methods=["GET", "POST"])
@role_required("student")
def preferences():
    user = get_current_user()
    uid = str(user["_id"])

    if request.method == "POST":
        email_digest = request.form.get("email_digest") == "on"
        change_alerts = request.form.get("change_alerts") == "on"
        set_notification_prefs(uid, email_digest, change_alerts)
        log_activity("notification_prefs_updated", user["email"])
        flash("Notification preferences saved.", "success")
        return redirect(url_for("notifications.preferences"))

    prefs = get_notification_prefs(uid)
    return render_template(
        "notifications_preferences.html", prefs=prefs, user=user
    )


@notifications_bp.route("")
@notifications_bp.route("/")
@role_required("student")
def inbox():
    user = get_current_user()
    uid = str(user["_id"])
    notifications = get_notifications(uid)
    return render_template(
        "notifications_inbox.html", notifications=notifications, user=user
    )


@notifications_bp.route("/<notification_id>/read", methods=["POST"])
@role_required("student")
def mark_read(notification_id):
    user = get_current_user()
    uid = str(user["_id"])
    mark_notifications_read(uid, [notification_id])
    return jsonify({"ok": True})


@notifications_bp.route("/<notification_id>/dismiss", methods=["POST"])
@role_required("student")
def mark_dismissed(notification_id):
    user = get_current_user()
    uid = str(user["_id"])
    dismiss_notification(uid, notification_id)
    return jsonify({"ok": True})


@notifications_bp.route("/admin/digest", methods=["POST"])
@role_required("admin")
def send_digest_route():
    """Manually trigger today's digest to all opted-in students."""
    admin = get_current_user()
    result = send_digest_for_today()
    log_activity("digest_sent", admin["email"], f"{result['students_contacted']} students")
    flash(
        f"Digest sent to {result['students_contacted']} students "
        f"({result['total_alerts_delivered']} alerts).",
        "success",
    )
    return redirect(url_for("notifications.preferences"))
