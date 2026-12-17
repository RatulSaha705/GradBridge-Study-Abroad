from flask import request, jsonify, redirect, url_for, flash
from . import professor_directory_bp
from .professor_directory_db import (
    upsert_pipeline_state,
    get_student_pipeline_list,
    update_pipeline_by_id,
    delete_pipeline_by_id
)
from ...auth_utils import get_current_user, log_activity


def _require_user():
    user = get_current_user()
    return user, (user["email"] if user else None)


def _owns_pipeline_item(bookmark_id, user_email):
    items = get_student_pipeline_list(user_email)
    return any(item["_id"] == bookmark_id for item in items)


# --- HTML Form ("Save Pipeline State") ---
@professor_directory_bp.route("/professors/<prof_id>/pipeline", methods=["POST"])
def save_pipeline_form(prof_id):
    user, student_email = _require_user()
    if not user:
        flash("Please sign in to save supervisors to your pipeline.", "warning")
        return redirect(url_for("auth.login"))

    stage = request.form.get("stage", "Shortlisted").strip()
    outreach_objective = request.form.get("outreach_objective", "").strip()

    saved = upsert_pipeline_state(student_email, prof_id, stage=stage, outreach_objective=outreach_objective)
    if saved:
        log_activity("UPDATED_SUPERVISOR_PIPELINE", student_email, f"{saved['professor_name']} -> {stage}")
        flash(f"Pipeline updated to '{stage}' for {saved['professor_name']}.", "success")
    return redirect(request.referrer or url_for("professor_directory.directory_page"))


# --- REST APIs for Postman (Feature 01 - Custom Pipeline Management) ---
@professor_directory_bp.route("/api/professors/pipeline", methods=["POST"])
def api_save_pipeline_state():
    user, student_email = _require_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    professor_id = data.get("professor_id", "").strip()
    stage = data.get("stage", "Shortlisted").strip()
    outreach_objective = data.get("outreach_objective", "").strip()

    if not professor_id:
        return jsonify({"status": "error", "message": "professor_id is required"}), 400
    if stage not in ("Shortlisted", "Contacted", "Interviewing"):
        return jsonify({"status": "error", "message": "stage must be Shortlisted, Contacted, or Interviewing"}), 400

    saved = upsert_pipeline_state(student_email, professor_id, stage=stage, outreach_objective=outreach_objective)
    if not saved:
        return jsonify({"status": "error", "message": "Invalid professor_id"}), 404

    log_activity("SAVED_PIPELINE_STATE", student_email, f"{saved['professor_name']} ({stage})")
    return jsonify({"status": "ok", "pipeline_item": saved}), 201


@professor_directory_bp.route("/api/professors/pipeline", methods=["GET"])
def api_get_pipeline():
    user, student_email = _require_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    stage = request.args.get("stage", "").strip() or None
    items = get_student_pipeline_list(student_email, stage=stage)
    return jsonify({
        "status": "ok",
        "student_email": student_email,
        "count": len(items),
        "pipeline": items
    }), 200


@professor_directory_bp.route("/api/professors/pipeline/<bookmark_id>", methods=["PUT"])
def api_update_pipeline(bookmark_id):
    user, student_email = _require_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    if not _owns_pipeline_item(bookmark_id, student_email):
        return jsonify({"status": "error", "message": "Forbidden: pipeline item not found for this user"}), 403

    data = request.get_json(silent=True) or {}
    stage = data.get("stage", "").strip()
    outreach_objective = data.get("outreach_objective")

    if stage not in ("Shortlisted", "Contacted", "Interviewing"):
        return jsonify({"status": "error", "message": "stage must be Shortlisted, Contacted, or Interviewing"}), 400

    updated = update_pipeline_by_id(bookmark_id, stage=stage, outreach_objective=outreach_objective)
    if not updated:
        return jsonify({"status": "error", "message": "Pipeline item not found"}), 404

    return jsonify({"status": "ok", "pipeline_item": updated}), 200


@professor_directory_bp.route("/api/professors/pipeline/<bookmark_id>", methods=["DELETE"])
def api_delete_pipeline(bookmark_id):
    user, student_email = _require_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    if not _owns_pipeline_item(bookmark_id, student_email):
        return jsonify({"status": "error", "message": "Forbidden: pipeline item not found for this user"}), 403

    deleted = delete_pipeline_by_id(bookmark_id)
    if not deleted:
        return jsonify({"status": "error", "message": "Pipeline item not found"}), 404
    return jsonify({"status": "ok", "message": "Supervisor removed from pipeline"}), 200