from flask import render_template, request, redirect, url_for, flash, abort
from ...auth_utils import role_required, get_current_user, log_activity
from . import scholarships_bp
from .scholarship_constants import (
    APPROVED_DESTINATIONS,
    APPROVED_DEGREE_LEVELS,
    APPROVED_IT_SUBJECTS,
    FUNDING_OPTIONS,
)
from .scholarship_catalog_db import (
    get_all_scholarships_for_admin,
    get_scholarship_by_id,
    create_scholarship,
    update_scholarship,
    set_scholarship_status,
)
from .scholarship_suggestions_db import (
    get_pending_suggestions,
    approve_suggestion,
    reject_suggestion,
)
from .scholarship_auto_import import import_from_url, AutoImportError
from ...features.notifications.change_detector import detect_and_record


def _parse_scholarship_form(form):
    title = form.get("title", "").strip()
    destination = form.get("destination", "").strip()
    degree_level = form.get("degree_level", "").strip()
    subject_tags = [t for t in form.getlist("subject_tags") if t in APPROVED_IT_SUBJECTS]

    errors = []
    if not title:
        errors.append("Scholarship title is required.")
    if destination not in APPROVED_DESTINATIONS:
        errors.append("Destination must be USA, Canada, Australia, or Germany.")
    if degree_level not in APPROVED_DEGREE_LEVELS:
        errors.append("Degree level must be Master's, PhD, or Master's & PhD.")

    data = {
        "title": title,
        "destination": destination,
        "institution": form.get("institution", ""),
        "intake": form.get("intake", ""),
        "degree_level": degree_level,
        "subject_tags": subject_tags,
        "funding_coverage": form.get("funding_coverage", ""),
        "nationality_restrictions": form.get("nationality_restrictions", ""),
        "deadline": form.get("deadline", ""),
        "deadline_timezone": form.get("deadline_timezone", ""),
        "official_url": form.get("official_url", ""),
        "last_verification_date": form.get("last_verification_date", ""),
        "notes": form.get("notes", ""),
    }
    return data, errors


@scholarships_bp.route("/admin")
@role_required("admin")
def admin_manage():
    status_filter = request.args.get("status", "").strip()
    items = get_all_scholarships_for_admin(status_filter)
    suggestions = get_pending_suggestions()
    return render_template(
        "scholarship_admin_manage.html",
        scholarships=items,
        suggestions=suggestions,
        status_filter=status_filter,
    )


@scholarships_bp.route("/admin/new", methods=["GET", "POST"])
@role_required("admin")
def admin_create():
    if request.method == "POST":
        data, errors = _parse_scholarship_form(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "scholarship_admin_form.html",
                mode="create",
                scholarship=data,
                destinations=APPROVED_DESTINATIONS,
                degree_levels=APPROVED_DEGREE_LEVELS,
                subjects=APPROVED_IT_SUBJECTS,
                funding_options=FUNDING_OPTIONS,
            )

        admin = get_current_user()
        create_scholarship(data, admin["email"])
        log_activity("scholarship_published", admin["email"], data["title"])
        flash(f"Published '{data['title']}'.", "success")
        return redirect(url_for("scholarships.admin_manage"))

    return render_template(
        "scholarship_admin_form.html",
        mode="create",
        scholarship={},
        destinations=APPROVED_DESTINATIONS,
        degree_levels=APPROVED_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        funding_options=FUNDING_OPTIONS,
    )

@scholarships_bp.route("/admin/import", methods=["POST"])
@role_required("admin")
def admin_import_from_url():
    url = request.form.get("source_url", "").strip()
    try:
        data, evidence, problems, _hash = import_from_url(url)
    except AutoImportError as e:
        flash(str(e), "error")
        return redirect(url_for("scholarships.admin_manage"))

    for p in problems:
        flash(f"Check this: {p}", "warning")
    flash("Fields were filled from the official page. Check each one before publishing.", "info")

    return render_template(
        "scholarship_admin_form.html",
        mode="create",
        scholarship=data,
        evidence=evidence,
        form_action=url_for("scholarships.admin_create"),
        destinations=APPROVED_DESTINATIONS,
        degree_levels=APPROVED_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        funding_options=FUNDING_OPTIONS,
    )

@scholarships_bp.route("/admin/<scholarship_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_edit(scholarship_id):
    existing = get_scholarship_by_id(scholarship_id)
    if not existing:
        abort(404)

    if request.method == "POST":
        data, errors = _parse_scholarship_form(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            data["id"] = scholarship_id
            return render_template(
                "scholarship_admin_form.html",
                mode="edit",
                scholarship=data,
                destinations=APPROVED_DESTINATIONS,
                degree_levels=APPROVED_DEGREE_LEVELS,
                subjects=APPROVED_IT_SUBJECTS,
                funding_options=FUNDING_OPTIONS,
            )

        admin = get_current_user()
        existing = get_scholarship_by_id(scholarship_id)
        update_scholarship(scholarship_id, data, admin["email"])
        detect_and_record(
            scholarship_id,
            data["title"],
            existing or {},
            data,
        )
        log_activity("scholarship_edited", admin["email"], data["title"])
        flash(f"Updated '{data['title']}'.", "success")
        return redirect(url_for("scholarships.admin_manage"))

    return render_template(
        "scholarship_admin_form.html",
        mode="edit",
        scholarship=existing,
        destinations=APPROVED_DESTINATIONS,
        degree_levels=APPROVED_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        funding_options=FUNDING_OPTIONS,
    )


@scholarships_bp.route("/admin/<scholarship_id>/archive", methods=["POST"])
@role_required("admin")
def admin_toggle_archive(scholarship_id):
    existing = get_scholarship_by_id(scholarship_id)
    if not existing:
        abort(404)

    new_status = "archived" if existing.get("status") == "published" else "published"
    set_scholarship_status(scholarship_id, new_status)
    admin = get_current_user()
    log_activity(f"scholarship_{new_status}", admin["email"], existing["title"])
    flash(f"Scholarship '{existing['title']}' is now {new_status}.", "success")
    return redirect(url_for("scholarships.admin_manage"))


@scholarships_bp.route("/admin/suggestions/<suggestion_id>/approve", methods=["POST"])
@role_required("admin")
def admin_approve_suggestion(suggestion_id):
    admin = get_current_user()
    title = approve_suggestion(suggestion_id, admin["email"])
    if title:
        log_activity("scholarship_suggestion_approved", admin["email"], title)
        flash(f"Approved and published '{title}' to the catalog.", "success")
    else:
        flash("Suggestion not found or already processed.", "warning")
    return redirect(url_for("scholarships.admin_manage"))


@scholarships_bp.route("/admin/suggestions/<suggestion_id>/reject", methods=["POST"])
@role_required("admin")
def admin_reject_suggestion(suggestion_id):
    admin = get_current_user()
    note = request.form.get("review_note", "")
    title = reject_suggestion(suggestion_id, admin["email"], note)
    if title:
        log_activity("scholarship_suggestion_rejected", admin["email"], title)
        flash(f"Rejected suggestion '{title}'.", "warning")
    else:
        flash("Suggestion not found or already processed.", "warning")
    return redirect(url_for("scholarships.admin_manage"))