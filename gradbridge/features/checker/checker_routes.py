"""Student-facing pages: run a check, preview, save, refresh and delete reports.
(Mentor what-if and admin insights live in checker_staff_routes.py.)"""
from flask import render_template, request, redirect, url_for, flash, abort

from ...auth_utils import role_required, get_current_user, log_activity
from ..programs.program_directory_db import get_saved_ids
from . import checker_bp
from .checker_constants import (
    MEETS, NOT_MET, CONFIRM, OVERALL_ALL_MET, OVERALL_CONFIRM, OVERALL_UNMET,
    APPROVED_DESTINATIONS, APPROVED_IT_SUBJECTS,
    MAX_PROGRAMS_PER_CHECK, MAX_REPORTS_PER_STUDENT, SCORING_NOTES,
)
from .checker_db import (
    list_selectable_programs, parse_check_request, evaluate, save_report,
    list_reports, get_report, delete_report, refresh_report, attach_staleness,
    count_reports,
)


@checker_bp.context_processor
def inject_checker_constants():
    """Status labels for the templates (so they never hard-code the strings)."""
    return {"CK": {"MEETS": MEETS, "NOT_MET": NOT_MET, "CONFIRM": CONFIRM,
                   "ALL_MET": OVERALL_ALL_MET, "OVERALL_CONFIRM": OVERALL_CONFIRM,
                   "UNMET": OVERALL_UNMET, "MAX_PROGRAMS": MAX_PROGRAMS_PER_CHECK}}


def _profile(user):
    return user.get("profile") or {}


def _profile_gaps(profile):
    """Friendly list of profile fields that will force 'Needs confirmation'."""
    labels = {
        "cgpa": "CGPA", "degree_level": "degree", "ielts_score": "IELTS score",
        "completed_courses": "completed courses",
    }
    return [name for key, name in labels.items() if not profile.get(key)]


def _empty_prefs():
    return {"countries": [], "subjects": [], "intake": ""}


def _home_page(user, selected_ids=(), prefs=None, ref_date="", title=""):
    profile = _profile(user)
    return render_template(
        "checker_home.html",
        programs=list_selectable_programs(),
        saved_ids=get_saved_ids(str(user["_id"])),
        selected_ids=set(selected_ids),
        prefs=prefs or _empty_prefs(),
        countries=APPROVED_DESTINATIONS,
        subjects=APPROVED_IT_SUBJECTS,
        ref_date=ref_date,
        title=title,
        profile_gaps=_profile_gaps(profile),
        report_count=count_reports(str(user["_id"])),
        max_reports=MAX_REPORTS_PER_STUDENT,
    )


# ----------------------------------------------------------------------------
# Run a check
# ----------------------------------------------------------------------------
@checker_bp.route("/")
@role_required("student")
def home():
    user = get_current_user()
    selected = request.args.getlist("program")
    if request.args.get("saved") == "1":
        selected = list(get_saved_ids(str(user["_id"])))[:MAX_PROGRAMS_PER_CHECK]
    return _home_page(user, selected_ids=selected)


@checker_bp.route("/run", methods=["POST"])
@role_required("student")
def run():
    user = get_current_user()
    program_ids, prefs, ref, title, errors = parse_check_request(request.form, request.form.getlist)
    if errors:
        for message in errors:
            flash(message, "error")
        return _home_page(user, program_ids, prefs, request.form.get("reference_date", ""), title)

    items, skipped = evaluate(_profile(user), program_ids, prefs, ref)
    if not items:
        flash("None of the selected programs are available any more.", "error")
        return redirect(url_for("checker.home"))
    if skipped:
        flash(f"{len(skipped)} selected program(s) are no longer published and were skipped.", "warning")

    return render_template(
        "checker_result.html",
        items=items, prefs=prefs, ref_date=ref.isoformat(), title=title,
        program_ids=[i["program_id"] for i in items],
        profile_gaps=_profile_gaps(_profile(user)),
        report_count=count_reports(str(user["_id"])),
        max_reports=MAX_REPORTS_PER_STUDENT,
    )


# ----------------------------------------------------------------------------
# Saved reports
# ----------------------------------------------------------------------------
@checker_bp.route("/reports/save", methods=["POST"])
@role_required("student")
def save():
    user = get_current_user()
    student_id = str(user["_id"])
    program_ids, prefs, ref, title, errors = parse_check_request(request.form, request.form.getlist)
    if errors:
        for message in errors:
            flash(message, "error")
        return redirect(url_for("checker.home"))
    if count_reports(student_id) >= MAX_REPORTS_PER_STUDENT:
        flash(f"You can keep up to {MAX_REPORTS_PER_STUDENT} reports. Delete an old one first.", "error")
        return redirect(url_for("checker.reports"))

    # The report is recomputed on the server, never trusted from the browser.
    report_id = save_report(student_id, title, program_ids, prefs, ref, _profile(user))
    if not report_id:
        flash("None of the selected programs are available any more.", "error")
        return redirect(url_for("checker.home"))
    log_activity("checker_report_saved", user["email"], f"{len(program_ids)} program(s)")
    flash("Match report saved.", "success")
    return redirect(url_for("checker.report_detail", report_id=report_id))


@checker_bp.route("/reports")
@role_required("student")
def reports():
    user = get_current_user()
    items = attach_staleness(list_reports(str(user["_id"])), _profile(user))
    return render_template("checker_reports.html", reports=items)


@checker_bp.route("/reports/<report_id>")
@role_required("student")
def report_detail(report_id):
    user = get_current_user()
    report = get_report(report_id, str(user["_id"]))
    if not report:
        abort(404)
    attach_staleness([report], _profile(user))
    return render_template("checker_report_detail.html", report=report)


@checker_bp.route("/reports/<report_id>/refresh", methods=["POST"])
@role_required("student")
def refresh(report_id):
    user = get_current_user()
    report = get_report(report_id, str(user["_id"]))
    if not report:
        abort(404)
    ok, dropped = refresh_report(report, _profile(user))
    if not ok:
        flash("None of this report's programs are available any more. Delete it or run a new check.", "error")
        return redirect(url_for("checker.report_detail", report_id=report_id))
    if dropped:
        flash("Removed from the report (no longer published): " + ", ".join(dropped), "warning")
    log_activity("checker_report_refreshed", user["email"], report["title"])
    flash("Report refreshed with your latest profile and the current program requirements.", "success")
    return redirect(url_for("checker.report_detail", report_id=report_id))


@checker_bp.route("/reports/<report_id>/delete", methods=["POST"])
@role_required("student")
def delete(report_id):
    user = get_current_user()
    report = get_report(report_id, str(user["_id"]))
    if not report or not delete_report(report_id, str(user["_id"])):
        abort(404)
    log_activity("checker_report_deleted", user["email"], report["title"])
    flash("Report deleted.", "success")
    return redirect(url_for("checker.reports"))


# ----------------------------------------------------------------------------
# Guide (students, mentors and admins can read how the rules work)
# ----------------------------------------------------------------------------
@checker_bp.route("/guide")
@role_required("student", "mentor", "admin")
def guide():
    return render_template("checker_guide.html", scoring=SCORING_NOTES)
