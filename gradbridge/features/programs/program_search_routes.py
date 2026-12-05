from flask import render_template, request, abort
from ...auth_utils import get_current_user
from . import programs_bp
from .program_constants import (
    APPROVED_DESTINATIONS, APPROVED_IT_SUBJECTS, PROGRAM_DEGREE_LEVELS, GRE_POLICIES,
)
from .program_directory_db import (
    search_programs, get_program_by_id, get_institution_by_id, get_saved_ids,
)


def _filters():
    return {
        "q": request.args.get("q", "").strip(),
        "country": request.args.get("country", "").strip(),
        "degree_level": request.args.get("degree_level", "").strip(),
        "subject": request.args.get("subject", "").strip(),
        "intake": request.args.get("intake", "").strip(),
        "gre_policy": request.args.get("gre_policy", "").strip(),
        "sort_by": request.args.get("sort_by", "name_asc").strip(),
    }


def _saved_for(user):
    if user and user["role"] == "student":
        return get_saved_ids(str(user["_id"]))
    return set()


@programs_bp.route("/")
def directory():
    filters = _filters()
    results = search_programs(**filters)
    return render_template(
        "program_directory.html",
        programs=results,
        filters=filters,
        saved_ids=_saved_for(get_current_user()),
        countries=APPROVED_DESTINATIONS,
        degree_levels=PROGRAM_DEGREE_LEVELS,
        subjects=APPROVED_IT_SUBJECTS,
        gre_policies=GRE_POLICIES,
    )


@programs_bp.route("/<program_id>")
def program_detail(program_id):
    program = get_program_by_id(program_id)
    if not program or program.get("status") != "published":
        abort(404)
    institution = get_institution_by_id(program["institution_id"])
    return render_template(
        "program_detail.html",
        program=program,
        institution=institution,
        is_saved=program["id"] in _saved_for(get_current_user()),
    )
