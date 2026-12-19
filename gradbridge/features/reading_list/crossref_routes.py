from flask import request, jsonify, render_template, redirect, url_for, flash, abort
from . import reading_list_bp
from .reading_list_db import (
    fetch_crossref_by_doi,
    search_crossref_by_author,
    get_professor_publications,
    attach_confirmed_doi,
    get_student_reading_list
)
from ..professor_directory.professor_directory_db import get_professor_by_id
from ...auth_utils import get_current_user, log_activity


def _current_email():
    user = get_current_user()
    return user["email"] if user else None


def _is_staff(user):
    return bool(user and user.get("role") in ("admin", "faculty", "professor"))


# --- HTML Page Matching Figma Frame 3 ---
@reading_list_bp.route("/professors/<prof_id>/reading-stream", methods=["GET"])
def reading_stream_page(prof_id):
    prof = get_professor_by_id(prof_id)
    if not prof:
        abort(404)

    student_email = _current_email()
    papers = get_professor_publications(prof_id)
    saved_items, _ = get_student_reading_list(student_email) if student_email else ([], {})
    saved_map = {item["publication_id"]: item for item in saved_items}

    author_query = request.args.get("author_query", "").strip()
    author_candidates = search_crossref_by_author(author_query, rows=4) if author_query else []

    resolved_count = sum(1 for p in papers if not p.get("has_partial_metadata"))
    resolved_pct = int((resolved_count / len(papers)) * 100) if papers else 100

    return render_template(
        "professor_reading_stream.html",
        professor=prof,
        papers=papers,
        saved_map=saved_map,
        active_count=len(saved_items),
        resolved_pct=resolved_pct,
        author_query=author_query,
        author_candidates=author_candidates
    )


@reading_list_bp.route("/professors/<prof_id>/attach-doi", methods=["POST"])
def attach_doi_form(prof_id):
    user = get_current_user()
    if not user:
        flash("Please sign in to attach a DOI.", "warning")
        return redirect(url_for("auth.login"))
    if not _is_staff(user):
        flash("Only verified faculty or admins can link DOIs to a professor profile.", "error")
        return redirect(url_for("reading_list.reading_stream_page", prof_id=prof_id))

    doi = request.form.get("doi", "").strip()
    if not doi:
        flash("Please enter a valid DOI.", "error")
        return redirect(url_for("reading_list.reading_stream_page", prof_id=prof_id))

    confirmed_by = f"{user.get('role', 'Staff').title()} ({user['email']})"
    attached = attach_confirmed_doi(prof_id, doi, confirmed_by=confirmed_by)
    if not attached:
        flash("Could not resolve DOI from Crossref REST API.", "error")
    else:
        log_activity("ATTACHED_CONFIRMED_DOI", user["email"], f"{doi} -> {prof_id}")
        flash(f"DOI {attached['doi']} verified and linked to profile.", "success")
    return redirect(url_for("reading_list.reading_stream_page", prof_id=prof_id))


# --- REST APIs for Postman (Feature 02 - Crossref Lookup & DOI Attachment) ---
@reading_list_bp.route("/api/crossref/lookup", methods=["GET"])
def api_crossref_lookup():
    doi = request.args.get("doi", "").strip()
    author = request.args.get("author", "").strip()

    if doi:
        meta = fetch_crossref_by_doi(doi)
        if not meta:
            return jsonify({"status": "error", "message": "DOI not found on Crossref"}), 404
        return jsonify({"status": "ok", "publication": meta}), 200

    if author:
        candidates = search_crossref_by_author(author, rows=5)
        return jsonify({
            "status": "ok",
            "note": "Author-name search results require human confirmation before linking.",
            "count": len(candidates),
            "candidates": candidates
        }), 200

    return jsonify({"status": "error", "message": "Provide either ?doi= or ?author= query parameter"}), 400


@reading_list_bp.route("/api/professors/<prof_id>/publications", methods=["GET"])
def api_get_professor_publications(prof_id):
    papers = get_professor_publications(prof_id)
    return jsonify({
        "status": "ok",
        "professor_id": prof_id,
        "count": len(papers),
        "publications": papers
    }), 200


@reading_list_bp.route("/api/professors/<prof_id>/publications", methods=["POST"])
def api_attach_professor_doi(prof_id):
    user = get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    if not _is_staff(user):
        return jsonify({"status": "error", "message": "Admin or faculty role required"}), 403

    data = request.get_json(silent=True) or {}
    doi = data.get("doi", "").strip()
    confirmed = data.get("human_confirmed", True)
    confirmed_by = data.get("confirmed_by", user["email"]).strip()

    if not doi:
        return jsonify({"status": "error", "message": "doi is required"}), 400
    if not confirmed:
        return jsonify({"status": "error", "message": "human_confirmed must be true before linking"}), 400

    attached = attach_confirmed_doi(prof_id, doi, confirmed_by=confirmed_by, manual_meta=data)
    if not attached:
        return jsonify({"status": "error", "message": "Invalid professor_id or unresolvable DOI"}), 400

    log_activity("ATTACHED_PUBLICATION_DOI", user["email"], f"{attached['doi']} ({prof_id})")
    return jsonify({"status": "created", "publication": attached}), 201