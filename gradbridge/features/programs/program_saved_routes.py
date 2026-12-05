from flask import render_template, redirect, url_for, flash, request
from ...auth_utils import role_required, get_current_user, log_activity
from . import programs_bp
from .program_directory_db import (
    get_program_by_id, get_saved_programs, save_program, unsave_program,
)


@programs_bp.route("/saved")
@role_required("student")
def saved_programs():
    user = get_current_user()
    return render_template("program_saved.html",
                           programs=get_saved_programs(str(user["_id"])))


@programs_bp.route("/<program_id>/save", methods=["POST"])
@role_required("student")
def toggle_save(program_id):
    user = get_current_user()
    program = get_program_by_id(program_id)
    if not program:
        flash("Program not found.", "error")
        return redirect(url_for("programs.directory"))

    student_id = str(user["_id"])
    if save_program(student_id, program["id"]):
        log_activity("program_saved", user["email"], program["program_name"])
        flash(f"Saved '{program['program_name']}'.", "success")
    else:
        unsave_program(student_id, program["id"])
        log_activity("program_unsaved", user["email"], program["program_name"])
        flash(f"Removed '{program['program_name']}' from your saved programs.", "warning")
    return redirect(request.referrer or url_for("programs.directory"))
