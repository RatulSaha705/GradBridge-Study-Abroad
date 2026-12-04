from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity
from . import scholarships_bp
from .scholarship_constants import (
    APPROVED_DESTINATIONS,
    APPROVED_DEGREE_LEVELS,
    APPROVED_IT_SUBJECTS,
    FUNDING_OPTIONS,
)
from .scholarship_admin_routes import _parse_scholarship_form
from .scholarship_suggestions_db import create_suggestion, get_suggestions_by_mentor


@scholarships_bp.route("/mentor/suggestions", methods=["GET", "POST"])
@role_required("mentor")
def mentor_suggestions():
    mentor = get_current_user()

    if request.method == "POST":
        if not mentor.get("is_verified"):
            flash("Only admin-verified mentors can submit scholarship suggestions.", "error")
            return redirect(url_for("scholarships.mentor_suggestions"))

        data, errors = _parse_scholarship_form(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            create_suggestion(data, mentor)
            log_activity("scholarship_suggested", mentor["email"], data["title"])
            flash(f"Submitted '{data['title']}' for Admin approval.", "success")
            return redirect(url_for("scholarships.mentor_suggestions"))

    my_suggestions = get_suggestions_by_mentor(str(mentor["_id"]))
    return render_template(
        "scholarship_mentor_suggest.html",
        mentor=mentor,
        suggestions=my_suggestions,
        destinations=APPROVED_DESTINATIONS,
        degree_levels=APPROVED_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        funding_options=FUNDING_OPTIONS,
    )