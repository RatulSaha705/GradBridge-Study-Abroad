from flask import render_template, request, jsonify, abort
from ...auth_utils import get_current_user
from . import scholarships_bp
from .scholarship_constants import (
    APPROVED_DESTINATIONS,
    APPROVED_DEGREE_LEVELS,
    APPROVED_IT_SUBJECTS,
    FUNDING_OPTIONS,
)
from .scholarship_catalog_db import search_scholarships, get_scholarship_by_id
from .scholarship_shortlist_db import get_shortlisted_ids


def _extract_filters():
    return {
        "q": request.args.get("q", "").strip(),
        "destination": request.args.get("destination", "").strip(),
        "degree_level": request.args.get("degree_level", "").strip(),
        "subject_tag": request.args.get("subject_tag", "").strip(),
        "funding_coverage": request.args.get("funding_coverage", "").strip(),
        "intake": request.args.get("intake", "").strip(),
        "include_expired": request.args.get("include_expired") == "1",
        "sort_by": request.args.get("sort_by", "deadline_asc").strip(),
    }


@scholarships_bp.route("/")
def catalog_search():
    filters = _extract_filters()
    results = search_scholarships(**filters)

    user = get_current_user()
    shortlisted_ids = (
        get_shortlisted_ids(str(user["_id"]))
        if user and user["role"] == "student"
        else set()
    )

    return render_template(
        "scholarship_catalog_search.html",
        scholarships=results,
        filters=filters,
        shortlisted_ids=shortlisted_ids,
        destinations=APPROVED_DESTINATIONS,
        degree_levels=APPROVED_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        funding_options=FUNDING_OPTIONS,
    )


@scholarships_bp.route("/<scholarship_id>")
def scholarship_detail(scholarship_id):
    item = get_scholarship_by_id(scholarship_id)
    if not item or item.get("status") != "published":
        abort(404)

    user = get_current_user()
    is_shortlisted = (
        scholarship_id in get_shortlisted_ids(str(user["_id"]))
        if user and user["role"] == "student"
        else False
    )
    return render_template(
        "scholarship_detail.html",
        scholarship=item,
        is_shortlisted=is_shortlisted,
    )


@scholarships_bp.route("/api/search")
def api_search():
    """REST JSON endpoint for scholarship search."""
    filters = _extract_filters()
    results = search_scholarships(**filters)
    payload = [
        {
            "id": s["id"],
            "title": s["title"],
            "destination": s["destination"],
            "institution": s["institution"],
            "intake": s["intake"],
            "degree_level": s["degree_level"],
            "subject_tags": s["subject_tags"],
            "funding_coverage": s["funding_coverage"],
            "nationality_restrictions": s["nationality_restrictions"],
            "deadline": s["deadline"],
            "deadline_timezone": s["deadline_timezone"],
            "official_url": s["official_url"],
            "last_verification_date": s["last_verification_date"],
            "is_expired": s["is_expired"],
        }
        for s in results
    ]
    return jsonify({"count": len(payload), "scholarships": payload})