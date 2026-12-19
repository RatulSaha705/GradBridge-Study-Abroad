from flask import request, jsonify, render_template
from . import research_opportunities_bp
from .opportunity_db import (
    create_professor_opportunity,
    create_external_opportunity,
    list_opportunities,
    get_opportunity_by_id,
    update_opportunity,
    save_opportunity,
    get_student_saved_map,
    submit_expression_of_interest,
    list_student_eois,
    list_professor_eois,
    get_eoi_by_id,
    update_eoi_status,
    VALID_EXTERNAL_PROGRESS
)
from ...auth_utils import get_current_user, log_activity


def _require_role(*allowed_roles):
    user = get_current_user()
    if not user:
        return None, (jsonify({"status": "error", "message": "Authentication required"}), 401)
    if allowed_roles and user.get("role") not in allowed_roles:
        return None, (jsonify({"status": "error", "message": f"Role must be one of: {', '.join(allowed_roles)}"}), 403)
    return user, None


# --- HTML Page ---
@research_opportunities_bp.route("/opportunities", methods=["GET"])
def opportunities_page():
    user = get_current_user()
    source_type = request.args.get("source_type", "").strip() or None
    degree_level = request.args.get("degree_level", "").strip() or None
    subject = request.args.get("subject", "").strip() or None

    opportunities = list_opportunities(
        source_type=source_type,
        degree_level=degree_level,
        subject=subject,
        status="Open"
    )
    saved_map = get_student_saved_map(user["email"]) if (user and user.get("role") == "student") else {}
    eois = []
    if user and user.get("role") == "student":
        eois = list_student_eois(user["email"])
    elif user and user.get("role") == "professor":
        eois = list_professor_eois(user["email"])

    return render_template(
        "research_opportunities.html",
        opportunities=opportunities,
        saved_map=saved_map,
        eois=eois,
        user_role=user.get("role") if user else None
    )


# --- REST APIs: Opportunities ---
@research_opportunities_bp.route("/api/opportunities", methods=["GET"])
def api_list_opportunities():
    items = list_opportunities(
        source_type=request.args.get("source_type", "").strip() or None,
        degree_level=request.args.get("degree_level", "").strip() or None,
        subject=request.args.get("subject", "").strip() or None,
        status=request.args.get("status", "Open").strip()
    )
    return jsonify({"status": "ok", "count": len(items), "opportunities": items}), 200


@research_opportunities_bp.route("/api/opportunities", methods=["POST"])
def api_create_opportunity():
    user, err = _require_role("professor", "admin")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    role = user.get("role")
    if role == "professor":
        created, error_msg = create_professor_opportunity(user["email"], data)
    else:
        created, error_msg = create_external_opportunity(user["email"], data)

    if error_msg:
        return jsonify({"status": "error", "message": error_msg}), 400

    log_activity("CREATED_OPPORTUNITY", user["email"], created["title"])
    return jsonify({"status": "created", "opportunity": created}), 201


@research_opportunities_bp.route("/api/opportunities/<opp_id>", methods=["PUT"])
def api_update_opportunity(opp_id):
    user, err = _require_role("professor", "admin")
    if err:
        return err

    opp = get_opportunity_by_id(opp_id)
    if not opp:
        return jsonify({"status": "error", "message": "Opportunity not found"}), 404
    if user.get("role") == "professor" and opp["posted_by_email"] != user["email"]:
        return jsonify({"status": "error", "message": "Forbidden: you can only edit your own openings"}), 403

    data = request.get_json(silent=True) or {}
    updated = update_opportunity(opp_id, data)
    if not updated:
        return jsonify({"status": "error", "message": "Invalid update fields or status"}), 400

    log_activity("UPDATED_OPPORTUNITY", user["email"], f"{opp_id} -> {updated['status']}")
    return jsonify({"status": "ok", "opportunity": updated}), 200


# --- REST APIs: Save & External Progress (Student) ---
@research_opportunities_bp.route("/api/opportunities/<opp_id>/save", methods=["POST"])
def api_save_opportunity(opp_id):
    user, err = _require_role("student")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    progress = data.get("progress", "Saved").strip()
    if progress not in VALID_EXTERNAL_PROGRESS:
        return jsonify({"status": "error", "message": f"progress must be one of: {', '.join(VALID_EXTERNAL_PROGRESS)}"}), 400

    saved = save_opportunity(user["email"], opp_id, progress=progress)
    if not saved:
        return jsonify({"status": "error", "message": "Opportunity not found"}), 404
    return jsonify({"status": "ok", "saved": saved}), 200


# --- REST APIs: Expressions of Interest ---
@research_opportunities_bp.route("/api/opportunities/<opp_id>/eoi", methods=["POST"])
def api_submit_eoi(opp_id):
    user, err = _require_role("student")
    if err:
        return err

    data = request.get_json(silent=True) or {}
    motivation = data.get("motivation", "").strip()
    if not motivation:
        return jsonify({"status": "error", "message": "motivation text is required"}), 400

    eoi, error_msg = submit_expression_of_interest(
        user["email"],
        opp_id,
        motivation=motivation,
        profile_snapshot=data.get("profile_snapshot", {})
    )
    if error_msg:
        return jsonify({"status": "error", "message": error_msg}), 400

    log_activity("SUBMITTED_EOI", user["email"], eoi["opportunity_title"])
    return jsonify({"status": "created", "eoi": eoi}), 201


@research_opportunities_bp.route("/api/eoi/<eoi_id>/status", methods=["PUT"])
def api_update_eoi_status(eoi_id):
    user, err = _require_role("student", "professor")
    if err:
        return err

    eoi = get_eoi_by_id(eoi_id)
    if not eoi:
        return jsonify({"status": "error", "message": "Expression of interest not found"}), 404

    data = request.get_json(silent=True) or {}
    new_status = data.get("status", "").strip()
    role = user.get("role")

    if role == "student":
        if eoi["student_email"] != user["email"]:
            return jsonify({"status": "error", "message": "Forbidden"}), 403
        if new_status != "Withdrawn":
            return jsonify({"status": "error", "message": "Students can only Withdraw an expression of interest"}), 403
    else:
        if eoi["professor_email"] != user["email"]:
            return jsonify({"status": "error", "message": "Forbidden"}), 403
        if new_status not in ("Reviewed", "Declined"):
            return jsonify({"status": "error", "message": "Professors can only set status to Reviewed or Declined"}), 403

    updated = update_eoi_status(eoi_id, new_status)
    log_activity("UPDATED_EOI_STATUS", user["email"], f"{eoi_id} -> {new_status}")
    return jsonify({"status": "ok", "eoi": updated}), 200