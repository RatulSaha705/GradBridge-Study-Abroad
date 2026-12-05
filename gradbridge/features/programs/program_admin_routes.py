from flask import render_template, request, redirect, url_for, flash, abort
from ...auth_utils import role_required, get_current_user, log_activity
from . import programs_bp
from .program_constants import (
    APPROVED_DESTINATIONS, APPROVED_IT_SUBJECTS, PROGRAM_DEGREE_LEVELS,
    GRE_POLICIES, TUITION_CURRENCIES, TUITION_PERIODS,
)
from .program_directory_db import (
    parse_institution, create_institution, get_institution_by_id, list_institutions,
    update_institution, delete_institution, count_programs_for_institution,
    parse_program, create_program, get_program_by_id, update_program,
    set_program_status, get_all_programs_for_admin,
)


def _form_dict(form):
    data = form.to_dict()
    data["subject_tags"] = form.getlist("subject_tags")
    return data


def _program_form(mode, program):
    return render_template(
        "program_admin_form.html",
        mode=mode,
        program=program,
        institutions=list_institutions(),
        degree_levels=PROGRAM_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        gre_policies=GRE_POLICIES,
        currencies=TUITION_CURRENCIES,
        periods=TUITION_PERIODS,
    )


@programs_bp.route("/admin")
@role_required("admin")
def admin_manage():
    status_filter = request.args.get("status", "").strip()
    institutions = list_institutions()
    for inst in institutions:
        inst["program_count"] = count_programs_for_institution(inst["id"])
    return render_template(
        "program_admin_manage.html",
        programs=get_all_programs_for_admin(status_filter),
        institutions=institutions,
        status_filter=status_filter,
    )


# ---- institutions -----------------------------------------------------------
@programs_bp.route("/admin/institutions/new", methods=["GET", "POST"])
@role_required("admin")
def admin_institution_create():
    if request.method == "POST":
        clean, errors = parse_institution(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("program_institution_form.html", mode="create",
                                   institution=clean, countries=APPROVED_DESTINATIONS)
        admin = get_current_user()
        create_institution(clean, admin["email"])
        log_activity("institution_created", admin["email"], clean["name"])
        flash(f"Added institution '{clean['name']}'.", "success")
        return redirect(url_for("programs.admin_manage"))
    return render_template("program_institution_form.html", mode="create",
                           institution={}, countries=APPROVED_DESTINATIONS)


@programs_bp.route("/admin/institutions/<institution_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_institution_edit(institution_id):
    existing = get_institution_by_id(institution_id)
    if not existing:
        abort(404)
    if request.method == "POST":
        clean, errors = parse_institution(request.form, exclude_id=institution_id)
        if errors:
            for e in errors:
                flash(e, "error")
            clean["id"] = institution_id
            return render_template("program_institution_form.html", mode="edit",
                                   institution=clean, countries=APPROVED_DESTINATIONS)
        admin = get_current_user()
        update_institution(institution_id, clean, admin["email"])
        log_activity("institution_updated", admin["email"], clean["name"])
        flash(f"Updated '{clean['name']}'.", "success")
        return redirect(url_for("programs.admin_manage"))
    return render_template("program_institution_form.html", mode="edit",
                           institution=existing, countries=APPROVED_DESTINATIONS)


@programs_bp.route("/admin/institutions/<institution_id>/delete", methods=["POST"])
@role_required("admin")
def admin_institution_delete(institution_id):
    inst = get_institution_by_id(institution_id)
    if not inst:
        abort(404)
    if count_programs_for_institution(institution_id) > 0:
        flash("Remove or archive this institution's programs first.", "error")
    else:
        delete_institution(institution_id)
        admin = get_current_user()
        log_activity("institution_deleted", admin["email"], inst["name"])
        flash(f"Deleted '{inst['name']}'.", "success")
    return redirect(url_for("programs.admin_manage"))


# ---- programs ---------------------------------------------------------------
@programs_bp.route("/admin/new", methods=["GET", "POST"])
@role_required("admin")
def admin_create():
    if not list_institutions():
        flash("Add an institution before publishing a program.", "warning")
        return redirect(url_for("programs.admin_institution_create"))
    if request.method == "POST":
        clean, errors = parse_program(_form_dict(request.form))
        if errors:
            for e in errors:
                flash(e, "error")
            shown = {**clean, **request.form.to_dict(),
                     "subject_tags": clean["subject_tags"],
                     "equivalence_ambiguous": clean["equivalence_ambiguous"]}
            return _program_form("create", shown)
        admin = get_current_user()
        create_program(clean, admin["email"])
        log_activity("program_published", admin["email"], clean["program_name"])
        flash(f"Published '{clean['program_name']}'.", "success")
        return redirect(url_for("programs.admin_manage"))
    return _program_form("create", {})


@programs_bp.route("/admin/<program_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_edit(program_id):
    existing = get_program_by_id(program_id)
    if not existing:
        abort(404)
    if request.method == "POST":
        clean, errors = parse_program(_form_dict(request.form), exclude_id=program_id)
        if errors:
            for e in errors:
                flash(e, "error")
            shown = dict(request.form.to_dict(), id=program_id,
                         subject_tags=clean["subject_tags"],
                         equivalence_ambiguous=bool(request.form.get("equivalence_ambiguous")))
            return _program_form("edit", shown)
        admin = get_current_user()
        update_program(program_id, clean, admin["email"])
        log_activity("program_edited", admin["email"], clean["program_name"])
        flash(f"Updated '{clean['program_name']}'.", "success")
        return redirect(url_for("programs.admin_manage"))
    return _program_form("edit", existing)


@programs_bp.route("/admin/<program_id>/archive", methods=["POST"])
@role_required("admin")
def admin_toggle_archive(program_id):
    existing = get_program_by_id(program_id)
    if not existing:
        abort(404)
    new_status = "archived" if existing["status"] == "published" else "published"
    set_program_status(program_id, new_status)
    admin = get_current_user()
    log_activity(f"program_{new_status}", admin["email"], existing["program_name"])
    flash(f"'{existing['program_name']}' is now {new_status}.", "success")
    return redirect(url_for("programs.admin_manage"))
