"""Mentor 'what-if' checks and admin insights for the Requirement Checker."""
from flask import render_template, request, redirect, url_for, flash

from ...auth_utils import role_required, get_current_user
from . import checker_bp
from .checker_constants import (
    APPROVED_DESTINATIONS, APPROVED_IT_SUBJECTS, MAX_PROGRAMS_PER_CHECK,
)
from .checker_db import list_selectable_programs, parse_check_request, evaluate, admin_insights


def _split_csv(value):
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def _hypothetical_profile(form):
    """A throw-away profile typed by the mentor/admin. It is never saved and
    never touches a real student's profile or reports."""
    get = lambda name: (form.get(name) or "").strip()
    return {
        "cgpa": get("cgpa"),
        "degree_level": get("degree_level"),
        "completed_courses": _split_csv(form.get("completed_courses")),
        "research_interests": _split_csv(form.get("research_interests")),
        "ielts_score": get("ielts_score"),
        "ielts_valid_until": get("ielts_valid_until"),
        "ielts_test_date": get("ielts_test_date"),
        "gre_score": get("gre_score"),
        "gre_valid_until": get("gre_valid_until"),
        "gre_test_date": get("gre_test_date"),
    }


@checker_bp.route("/what-if", methods=["GET", "POST"])
@role_required("mentor", "admin")
def what_if():
    user = get_current_user()
    if user["role"] == "mentor" and not user.get("is_verified"):
        flash("An administrator must verify your mentor account before you can use What-if checks.", "warning")
        return redirect(url_for("dashboard.mentor_dashboard"))

    context = dict(
        programs=list_selectable_programs(),
        saved_ids=set(),
        selected_ids=set(),
        prefs={"countries": [], "subjects": [], "intake": ""},
        countries=APPROVED_DESTINATIONS,
        subjects=APPROVED_IT_SUBJECTS,
        ref_date="",
        form=request.form if request.method == "POST" else {},
        items=None,
    )
    if request.method == "POST":
        program_ids, prefs, ref, _title, errors = parse_check_request(request.form, request.form.getlist)
        context.update(selected_ids=set(program_ids), prefs=prefs,
                       ref_date=request.form.get("reference_date", ""))
        if errors:
            for message in errors:
                flash(message, "error")
        else:
            items, skipped = evaluate(_hypothetical_profile(request.form), program_ids, prefs, ref)
            if skipped:
                flash(f"{len(skipped)} selected program(s) are no longer published and were skipped.", "warning")
            context.update(items=items, result_ref=ref.isoformat())
    return render_template("checker_whatif.html", **context)


@checker_bp.route("/admin/insights")
@role_required("admin")
def admin_insights_page():
    return render_template("checker_admin_insights.html", stats=admin_insights())
