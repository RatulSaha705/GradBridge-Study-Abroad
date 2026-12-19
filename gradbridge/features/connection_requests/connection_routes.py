from flask import request, jsonify
from . import connection_requests_bp
from .connection_db import (
    DEFAULT_MAX_ACTIVE_REQUESTS,
    create_connection_request,
    get_connection_request_by_id,
    list_student_requests,
    list_professor_requests,
    update_request_status,
    add_thread_message,
    log_external_outreach,
    list_external_outreach,
    block_user,
    create_report,
    get_reports
)
from ...auth_utils import get_current_user, log_activity
from flask import render_template, redirect, url_for, flash

def _require_role(*allowed_roles):
    user = get_current_user()
    if not user:
        return None, (jsonify({"status": "error", "message": "Authentication required"}), 401)
    if allowed_roles and user.get("role") not in allowed_roles:
        return None, (jsonify({"status": "error", "message": f"Role must be one of: {', '.join(allowed_roles)}"}), 403)
    return user, None


def _is_participant(req_doc, user):
    if not req_doc or not user:
        return False
    return user["email"] in (req_doc.get("student_email"), req_doc.get("professor_email"))


# --- 1. Student creates a connection request ---
@connection_requests_bp.route("/api/connections", methods=["POST"])
def api_create_connection():
    user, err = _require_role("student")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    professor_id = data.get("professor_id", "").strip()
    research_intro = data.get("research_intro", "").strip()
    shared_fields = data.get("shared_profile_fields", [])
    max_active = int(data.get("max_active_cap", DEFAULT_MAX_ACTIVE_REQUESTS))

    if not professor_id or not research_intro:
        return jsonify({"status": "error", "message": "professor_id and research_intro are required"}), 400

    created, error_msg = create_connection_request(
        user["email"],
        professor_id,
        research_intro,
        shared_fields,
        max_active=max_active
    )
    if error_msg:
        return jsonify({"status": "error", "message": error_msg}), 400

    log_activity("CREATED_CONNECTION_REQUEST", user["email"], created["professor_name"])
    return jsonify({"status": "created", "request": created}), 201


# --- 2. List requests (scoped by role) ---
@connection_requests_bp.route("/api/connections", methods=["GET"])
def api_list_connections():
    user, err = _require_role("student", "professor", "admin")
    if err:
        return err

    status = request.args.get("status", "").strip() or None
    role = user.get("role")

    if role == "student":
        items = list_student_requests(user["email"], status=status)
    elif role == "professor":
        items = list_professor_requests(user["email"], status=status)
    else:
        # Admin can view by student_email or professor_email if provided
        email = request.args.get("email", "").strip()
        items = list_student_requests(email, status=status) if email else []

    return jsonify({"status": "ok", "count": len(items), "requests": items}), 200


# --- 3. Update status (Student: Withdrawn; Professor: Accepted/Declined/Closed) ---
@connection_requests_bp.route("/api/connections/<request_id>/status", methods=["PUT"])
def api_update_connection_status(request_id):
    user, err = _require_role("student", "professor", "admin")
    if err:
        return err

    req_doc = get_connection_request_by_id(request_id)
    if not req_doc:
        return jsonify({"status": "error", "message": "Connection request not found"}), 404

    data = request.get_json(silent=True) or {}
    new_status = data.get("status", "").strip()
    role = user.get("role")

    if role == "student":
        if req_doc["student_email"] != user["email"]:
            return jsonify({"status": "error", "message": "Forbidden"}), 403
        if new_status != "Withdrawn":
            return jsonify({"status": "error", "message": "Students can only set status to Withdrawn"}), 403
    elif role == "professor":
        if req_doc["professor_email"] != user["email"]:
            return jsonify({"status": "error", "message": "Forbidden"}), 403
        if new_status not in ("Accepted", "Declined", "Closed"):
            return jsonify({"status": "error", "message": "Professors can set status to Accepted, Declined, or Closed"}), 403

    updated = update_request_status(request_id, new_status)
    log_activity("UPDATED_CONNECTION_STATUS", user["email"], f"{request_id} -> {new_status}")
    return jsonify({"status": "ok", "request": updated}), 200


# --- 4. Private reply thread (only Accepted requests, only participants) ---
@connection_requests_bp.route("/api/connections/<request_id>/messages", methods=["POST"])
def api_send_message(request_id):
    user, err = _require_role("student", "professor")
    if err:
        return err

    req_doc = get_connection_request_by_id(request_id)
    if not req_doc:
        return jsonify({"status": "error", "message": "Connection request not found"}), 404
    if not _is_participant(req_doc, user):
        return jsonify({"status": "error", "message": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    body = data.get("body", "").strip()
    if not body:
        return jsonify({"status": "error", "message": "Message body is required"}), 400

    updated, error_msg = add_thread_message(request_id, user["email"], user.get("role"), body)
    if error_msg:
        return jsonify({"status": "error", "message": error_msg}), 400

    return jsonify({"status": "ok", "request": updated}), 201


# --- 5. Manual external outreach log (for unclaimed profiles) ---
@connection_requests_bp.route("/api/connections/external", methods=["POST"])
def api_log_external_outreach():
    user, err = _require_role("student")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    professor_id = data.get("professor_id", "").strip()
    if not professor_id:
        return jsonify({"status": "error", "message": "professor_id is required"}), 400

    logged = log_external_outreach(
        user["email"],
        professor_id,
        contact_url=data.get("contact_url", ""),
        note=data.get("note", ""),
        status=data.get("status", "Sent")
    )
    if not logged:
        return jsonify({"status": "error", "message": "Invalid professor_id"}), 404

    log_activity("LOGGED_EXTERNAL_OUTREACH", user["email"], logged["professor_name"])
    return jsonify({"status": "created", "outreach": logged}), 201


@connection_requests_bp.route("/api/connections/external", methods=["GET"])
def api_list_external_outreach():
    user, err = _require_role("student")
    if err:
        return err
    items = list_external_outreach(user["email"])
    return jsonify({"status": "ok", "count": len(items), "outreach_logs": items}), 200


# --- 6. Blocking & Reporting ---
@connection_requests_bp.route("/api/connections/block", methods=["POST"])
def api_block_user():
    user, err = _require_role("student", "professor")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    blocked_email = data.get("blocked_email", "").strip()
    if not blocked_email:
        return jsonify({"status": "error", "message": "blocked_email is required"}), 400

    block = block_user(user["email"], blocked_email, reason=data.get("reason", ""))
    log_activity("BLOCKED_USER", user["email"], blocked_email)
    return jsonify({"status": "ok", "block": block}), 201


@connection_requests_bp.route("/api/connections/report", methods=["POST"])
def api_report_user():
    user, err = _require_role("student", "professor", "mentor")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    reported_email = data.get("reported_email", "").strip()
    reason = data.get("reason", "").strip()
    if not reported_email or not reason:
        return jsonify({"status": "error", "message": "reported_email and reason are required"}), 400

    report = create_report(user["email"], reported_email, request_id=data.get("request_id"), reason=reason)
    log_activity("REPORTED_USER", user["email"], reported_email)
    return jsonify({"status": "created", "report": report}), 201


@connection_requests_bp.route("/api/connections/reports", methods=["GET"])
def api_list_reports():
    user, err = _require_role("admin")
    if err:
        return err
    status = request.args.get("status", "").strip() or None
    reports = get_reports(status=status)
    return jsonify({"status": "ok", "count": len(reports), "reports": reports}), 200


from ...db import get_db

@connection_requests_bp.route("/connections", methods=["GET"])
def connections_page():
    user = get_current_user()
    if not user:
        flash("Please sign in to view your connection requests.", "warning")
        return redirect(url_for("auth.login"))

    status = request.args.get("status", "").strip() or None
    role = user.get("role")
    professors_list = []

    if role == "student":
        requests_list = list_student_requests(user["email"], status=status)
        external_logs = list_external_outreach(user["email"])
        # Fetch professors so the student can pick one in the UI form
        db = get_db()
        for p in db.professors.find().sort("name", 1):
            professors_list.append({
                "_id": str(p["_id"]),
                "name": p.get("name", "Unknown"),
                "institution": p.get("institution", ""),
                "verification_status": p.get("verification_status", "")
            })
    elif role == "professor":
        requests_list = list_professor_requests(user["email"], status=status)
        external_logs = []
    else:
        requests_list = []
        external_logs = []

    return render_template(
        "connection_requests.html",
        requests_list=requests_list,
        external_logs=external_logs,
        professors_list=professors_list,
        active_status=status or "All",
        user_role=role
    )