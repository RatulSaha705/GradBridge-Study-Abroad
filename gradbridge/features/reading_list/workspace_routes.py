from flask import request, jsonify, render_template, redirect, url_for, flash
from . import reading_list_bp
from .reading_list_db import (
    save_paper_to_reading_list,
    get_student_reading_list,
    update_reading_list_item,
    remove_reading_list_item
)
from ...auth_utils import get_current_user, log_activity


def _active_email(data=None):
    user = get_current_user()
    if user:
        return user["email"]
    if data and data.get("student_email"):
        return data["student_email"].strip()
    return request.args.get("student_email", "antu.das@bracu.ac.bd").strip()


# --- HTML Routes Matching Figma Frame 4 ---
@reading_list_bp.route("/reading-workspace", methods=["GET"])
def reading_workspace_page():
    student_email = _active_email()
    status_filter = request.args.get("status", "All").strip()
    selected_id = request.args.get("selected", "").strip()

    items, counts = get_student_reading_list(student_email, status_filter=status_filter)
    active_item = None
    if items:
        active_item = next((i for i in items if i["_id"] == selected_id), items[0])

    return render_template(
        "student_reading_workspace.html",
        items=items,
        counts=counts,
        status_filter=status_filter,
        active_item=active_item,
        student_email=student_email
    )


@reading_list_bp.route("/reading-workspace/add/<pub_id>", methods=["POST"])
def add_to_workspace_form(pub_id):
    student_email = _active_email()
    saved = save_paper_to_reading_list(student_email, pub_id, status="Unread")
    if saved:
        log_activity("ADDED_TO_READING_LIST", student_email, saved["title"])
        flash("Added paper to your Reading Workspace.", "success")
    return redirect(request.referrer or url_for("reading_list.reading_workspace_page"))


@reading_list_bp.route("/reading-workspace/<item_id>/update", methods=["POST"])
def update_workspace_item_form(item_id):
    status = request.form.get("status")
    observation = request.form.get("research_observation")
    angle = request.form.get("cold_email_angle")

    updated = update_reading_list_item(
        item_id,
        status=status,
        research_observation=observation,
        cold_email_angle=angle
    )
    if updated:
        flash("Workspace status and outreach notes saved.", "success")
    return redirect(url_for("reading_list.reading_workspace_page", selected=item_id))


@reading_list_bp.route("/reading-workspace/<item_id>/remove", methods=["POST"])
def remove_workspace_item_form(item_id):
    remove_reading_list_item(item_id)
    flash("Removed paper from your reading list.", "info")
    return redirect(url_for("reading_list.reading_workspace_page"))


# --- REST APIs for Postman (Feature 02 - Student Reading List & Notes CRUD) ---
@reading_list_bp.route("/api/reading-list", methods=["POST"])
def api_add_to_reading_list():
    data = request.get_json(silent=True) or {}
    student_email = _active_email(data)
    publication_id = data.get("publication_id", "").strip()
    status = data.get("status", "Unread").strip()

    if not publication_id:
        return jsonify({"status": "error", "message": "publication_id is required"}), 400

    item = save_paper_to_reading_list(student_email, publication_id, status=status)
    if not item:
        return jsonify({"status": "error", "message": "Invalid publication_id"}), 404

    log_activity("SAVED_PAPER_TO_READING_LIST", student_email, item["doi"])
    return jsonify({"status": "created", "reading_item": item}), 201


@reading_list_bp.route("/api/reading-list", methods=["GET"])
def api_get_reading_list():
    student_email = _active_email()
    status_filter = request.args.get("status", "All").strip()
    items, counts = get_student_reading_list(student_email, status_filter=status_filter)
    return jsonify({
        "status": "ok",
        "student_email": student_email,
        "progress_counts": counts,
        "items": items
    }), 200


@reading_list_bp.route("/api/reading-list/<item_id>", methods=["PUT"])
def api_update_reading_list_item(item_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    research_observation = data.get("research_observation")
    cold_email_angle = data.get("cold_email_angle")

    if status and status not in ("Unread", "Reading", "Read"):
        return jsonify({"status": "error", "message": "status must be Unread, Reading, or Read"}), 400

    updated = update_reading_list_item(
        item_id,
        status=status,
        research_observation=research_observation,
        cold_email_angle=cold_email_angle
    )
    if not updated:
        return jsonify({"status": "error", "message": "Reading list item not found"}), 404

    return jsonify({"status": "ok", "reading_item": updated}), 200


@reading_list_bp.route("/api/reading-list/<item_id>", methods=["DELETE"])
def api_delete_reading_list_item(item_id):
    deleted = remove_reading_list_item(item_id)
    if not deleted:
        return jsonify({"status": "error", "message": "Reading list item not found"}), 404
    return jsonify({"status": "ok", "message": "Paper removed from reading list"}), 200