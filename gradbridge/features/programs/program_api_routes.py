"""REST/JSON endpoints for Feature 01 - University and Program Requirements
Directory. They use the same session cookie as the website, so log in first
(POST /auth/login) and Postman will keep the cookie automatically."""
from flask import request, jsonify
from ...auth_utils import get_current_user, log_activity
from . import programs_bp
from .program_api_auth import api_role_required
from .program_directory_db import (
    parse_institution, create_institution, get_institution_by_id,
    list_institutions, update_institution, delete_institution,
    count_programs_for_institution,
    parse_program, create_program, get_program_by_id, update_program,
    set_program_status, delete_program, search_programs,
    save_program, unsave_program, get_saved_programs,
)


def _json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def _bad_body():
    return jsonify({"error": "Send a JSON object body with Content-Type: application/json."}), 400


# ============================================================================
# PUBLIC - read the directory
# ============================================================================
@programs_bp.route("/api/institutions", methods=["GET"])
def api_list_institutions():
    items = list_institutions(request.args.get("country", "").strip())
    return jsonify({"count": len(items), "institutions": items})


@programs_bp.route("/api/programs", methods=["GET"])
def api_search_programs():
    results = search_programs(
        q=request.args.get("q", "").strip(),
        country=request.args.get("country", "").strip(),
        degree_level=request.args.get("degree_level", "").strip(),
        subject=request.args.get("subject", "").strip(),
        intake=request.args.get("intake", "").strip(),
        gre_policy=request.args.get("gre_policy", "").strip(),
        sort_by=request.args.get("sort_by", "name_asc").strip(),
    )
    try:
        page = max(int(request.args.get("page", 1)), 1)
        limit = min(max(int(request.args.get("limit", 10)), 1), 50)
    except ValueError:
        return jsonify({"error": "page and limit must be integers."}), 400
    start = (page - 1) * limit
    return jsonify({
        "total": len(results),
        "page": page,
        "count": len(results[start:start + limit]),
        "programs": results[start:start + limit],
    })


@programs_bp.route("/api/programs/<program_id>", methods=["GET"])
def api_program_detail(program_id):
    program = get_program_by_id(program_id)
    if not program or program.get("status") != "published":
        return jsonify({"error": "Program not found."}), 404
    program["institution"] = get_institution_by_id(program["institution_id"])
    return jsonify(program)


# ============================================================================
# ADMIN - maintain institutions
# ============================================================================
@programs_bp.route("/api/admin/institutions", methods=["POST"])
@api_role_required("admin")
def api_create_institution():
    data = _json_body()
    if data is None:
        return _bad_body()
    clean, errors = parse_institution(data)
    if errors:
        return jsonify({"error": "Validation failed.", "details": errors}), 422
    admin = get_current_user()
    new_id = create_institution(clean, admin["email"])
    log_activity("institution_created", admin["email"], clean["name"])
    return jsonify(get_institution_by_id(new_id)), 201


@programs_bp.route("/api/admin/institutions/<institution_id>", methods=["PUT"])
@api_role_required("admin")
def api_update_institution(institution_id):
    if not get_institution_by_id(institution_id):
        return jsonify({"error": "Institution not found."}), 404
    data = _json_body()
    if data is None:
        return _bad_body()
    clean, errors = parse_institution(data, exclude_id=institution_id)
    if errors:
        return jsonify({"error": "Validation failed.", "details": errors}), 422
    admin = get_current_user()
    update_institution(institution_id, clean, admin["email"])
    log_activity("institution_updated", admin["email"], clean["name"])
    return jsonify(get_institution_by_id(institution_id))


@programs_bp.route("/api/admin/institutions/<institution_id>", methods=["DELETE"])
@api_role_required("admin")
def api_delete_institution(institution_id):
    inst = get_institution_by_id(institution_id)
    if not inst:
        return jsonify({"error": "Institution not found."}), 404
    if count_programs_for_institution(institution_id) > 0:
        return jsonify({"error": "Delete or move this institution's programs first."}), 409
    delete_institution(institution_id)
    admin = get_current_user()
    log_activity("institution_deleted", admin["email"], inst["name"])
    return jsonify({"message": "Institution deleted.", "id": institution_id})


# ============================================================================
# ADMIN - maintain programs
# ============================================================================
@programs_bp.route("/api/admin/programs", methods=["POST"])
@api_role_required("admin")
def api_create_program():
    data = _json_body()
    if data is None:
        return _bad_body()
    clean, errors = parse_program(data)
    if errors:
        return jsonify({"error": "Validation failed.", "details": errors}), 422
    admin = get_current_user()
    new_id = create_program(clean, admin["email"])
    log_activity("program_published", admin["email"], clean["program_name"])
    return jsonify(get_program_by_id(new_id)), 201


@programs_bp.route("/api/admin/programs/<program_id>", methods=["PUT"])
@api_role_required("admin")
def api_update_program(program_id):
    existing = get_program_by_id(program_id)
    if not existing:
        return jsonify({"error": "Program not found."}), 404
    data = _json_body()
    if data is None:
        return _bad_body()
    merged = {**existing, **data}          # PUT may send only the fields to change
    clean, errors = parse_program(merged, exclude_id=program_id)
    if errors:
        return jsonify({"error": "Validation failed.", "details": errors}), 422
    admin = get_current_user()
    update_program(program_id, clean, admin["email"])
    log_activity("program_edited", admin["email"], clean["program_name"])
    return jsonify(get_program_by_id(program_id))


@programs_bp.route("/api/admin/programs/<program_id>/status", methods=["PATCH"])
@api_role_required("admin")
def api_program_status(program_id):
    existing = get_program_by_id(program_id)
    if not existing:
        return jsonify({"error": "Program not found."}), 404
    data = _json_body()
    if data is None or data.get("status") not in ("published", "archived"):
        return jsonify({"error": "status must be 'published' or 'archived'."}), 422
    set_program_status(program_id, data["status"])
    admin = get_current_user()
    log_activity(f"program_{data['status']}", admin["email"], existing["program_name"])
    return jsonify(get_program_by_id(program_id))


@programs_bp.route("/api/admin/programs/<program_id>", methods=["DELETE"])
@api_role_required("admin")
def api_delete_program(program_id):
    existing = get_program_by_id(program_id)
    if not existing:
        return jsonify({"error": "Program not found."}), 404
    delete_program(program_id)
    admin = get_current_user()
    log_activity("program_deleted", admin["email"], existing["program_name"])
    return jsonify({"message": "Program deleted.", "id": program_id})


# ============================================================================
# STUDENT - saved programs
# ============================================================================
@programs_bp.route("/api/saved", methods=["GET"])
@api_role_required("student")
def api_list_saved():
    user = get_current_user()
    items = get_saved_programs(str(user["_id"]))
    return jsonify({"count": len(items), "programs": items})


@programs_bp.route("/api/saved", methods=["POST"])
@api_role_required("student")
def api_save_program():
    data = _json_body()
    if data is None or not data.get("program_id"):
        return jsonify({"error": "program_id is required in the JSON body."}), 400
    program = get_program_by_id(str(data["program_id"]))
    if not program or program.get("status") != "published":
        return jsonify({"error": "Program not found."}), 404
    user = get_current_user()
    if not save_program(str(user["_id"]), program["id"]):
        return jsonify({"error": "Program is already saved."}), 409
    log_activity("program_saved", user["email"], program["program_name"])
    return jsonify({"message": "Program saved.", "program_id": program["id"]}), 201


@programs_bp.route("/api/saved/<program_id>", methods=["DELETE"])
@api_role_required("student")
def api_unsave_program(program_id):
    user = get_current_user()
    if not unsave_program(str(user["_id"]), program_id):
        return jsonify({"error": "Saved program not found."}), 404
    log_activity("program_unsaved", user["email"], program_id)
    return jsonify({"message": "Program removed from your saved list."})
