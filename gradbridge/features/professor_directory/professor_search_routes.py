from flask import request, jsonify, render_template, abort
from . import professor_directory_bp
from .professor_directory_db import (
    search_professors,
    get_professor_by_id,
    create_professor_record,
    get_student_pipeline_map
)
from ...auth_utils import get_current_user, log_activity


def _active_student_email():
    user = get_current_user()
    return user["email"] if user else "antu.das@bracu.ac.bd"


# --- HTML Routes Matching Figma Frame 1 & Frame 2 ---
@professor_directory_bp.route("/professors", methods=["GET"])
def directory_page():
    q = request.args.get("q", "").strip()
    country = request.args.get("country", "").strip()
    research_domain = request.args.get("research_domain", "").strip()
    funding = request.args.get("funding", "").strip()
    sort_by = request.args.get("sort", "ra_first").strip()

    ra_ta = True if funding == "ra_ta" else None
    grants = True if funding == "grants" else None

    professors = search_professors(
        search_query=q or None,
        country=country or None,
        research_domain=research_domain or None,
        ra_ta_available=ra_ta,
        has_ongoing_grants=grants,
        sort_by=sort_by
    )
    pipeline_map = get_student_pipeline_map(_active_student_email())
    return render_template(
        "professor_directory.html",
        professors=professors,
        pipeline_map=pipeline_map,
        student_email=_active_student_email()
    )


@professor_directory_bp.route("/professors/<prof_id>", methods=["GET"])
def professor_detail_page(prof_id):
    prof = get_professor_by_id(prof_id)
    if not prof:
        abort(404)
    pipeline_map = get_student_pipeline_map(_active_student_email())
    return render_template(
        "professor_detail.html",
        professor=prof,
        pipeline_item=pipeline_map.get(prof_id),
        student_email=_active_student_email()
    )


# --- REST APIs for Postman (Feature 01 - Directory & Search) ---
@professor_directory_bp.route("/api/professors", methods=["GET"])
def api_search_professors():
    q = request.args.get("q", "").strip()
    country = request.args.get("country", "").strip()
    institution = request.args.get("institution", "").strip()
    department = request.args.get("department", "").strip()
    research_domain = request.args.get("research_domain", "").strip()
    funding_param = request.args.get("ra_ta_available", "").strip().lower()
    sort_by = request.args.get("sort", "ra_first").strip()

    ra_ta = True if funding_param == "true" else (False if funding_param == "false" else None)

    professors = search_professors(
        search_query=q or None,
        country=country or None,
        institution=institution or None,
        department=department or None,
        research_domain=research_domain or None,
        ra_ta_available=ra_ta,
        sort_by=sort_by
    )
    return jsonify({
        "status": "ok",
        "matched_count": len(professors),
        "professors": professors
    }), 200


@professor_directory_bp.route("/api/professors/<prof_id>", methods=["GET"])
def api_get_professor_detail(prof_id):
    prof = get_professor_by_id(prof_id)
    if not prof:
        return jsonify({"status": "error", "message": "Professor not found"}), 404
    return jsonify({"status": "ok", "professor": prof}), 200


@professor_directory_bp.route("/api/professors", methods=["POST"])
def api_create_professor():
    data = request.get_json(silent=True) or {}
    required = ["name", "country", "institution", "department"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"status": "error", "message": f"Missing required fields: {', '.join(missing)}"}), 400

    created = create_professor_record(data)
    user = get_current_user()
    actor = user["email"] if user else "antu.das@bracu.ac.bd"
    log_activity("CREATED_PROFESSOR_PROFILE", actor, created["name"])

    return jsonify({"status": "created", "professor": created}), 201