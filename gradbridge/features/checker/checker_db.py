"""MongoDB layer for saved match reports (collection: checker_reports)."""
from datetime import date
from bson import ObjectId

from ...db import get_db
from ...auth_utils import utcnow
from ..programs.program_directory_db import annotate_program
from .checker_constants import (
    ENGINE_VERSION, APPROVED_DESTINATIONS, APPROVED_IT_SUBJECTS,
    MAX_PROGRAMS_PER_CHECK, MAX_REPORTS_PER_STUDENT, MAX_TITLE_LENGTH,
)
from .checker_engine import (
    run_check, profile_version, rule_version, parse_date, program_data_gaps,
)


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def _oid(value):
    return ObjectId(str(value)) if ObjectId.is_valid(str(value)) else None


def _oids(values):
    return [o for o in (_oid(v) for v in values) if o]


def report_to_public(doc):
    if not doc:
        return doc
    out = dict(doc)
    out["id"] = str(out.pop("_id"))
    for key in ("created_at", "refreshed_at", "updated_at"):
        if out.get(key):
            out[key] = out[key].strftime("%Y-%m-%d %H:%M UTC")
    return out


def load_programs(program_ids, published_only=True):
    """Programs in the order requested (duplicates removed)."""
    ids = list(dict.fromkeys(str(i) for i in program_ids))
    if not ids:
        return []
    query = {"_id": {"$in": _oids(ids)}}
    if published_only:
        query["status"] = "published"
    found = {str(d["_id"]): annotate_program(d) for d in get_db().programs.find(query)}
    return [found[i] for i in ids if i in found]


def list_selectable_programs():
    """Published programs offered in the picker."""
    docs = get_db().programs.find({"status": "published"}).sort(
        [("country", 1), ("institution_name", 1), ("program_name", 1)])
    return [annotate_program(d) for d in docs]


# ----------------------------------------------------------------------------
# Reading the submitted form / JSON
# ----------------------------------------------------------------------------
def parse_check_request(data, getlist):
    """Turn form data into (program_ids, prefs, reference_date, title, errors).
    `getlist(name)` returns every value of a repeated field."""
    errors = []
    program_ids = list(dict.fromkeys(getlist("program_ids")))
    if not program_ids:
        errors.append("Select at least one program to check.")
    if len(program_ids) > MAX_PROGRAMS_PER_CHECK:
        errors.append(f"You can check at most {MAX_PROGRAMS_PER_CHECK} programs at a time.")

    countries = [c for c in getlist("pref_countries") if c in APPROVED_DESTINATIONS]
    subjects = [s for s in getlist("pref_subjects") if s in APPROVED_IT_SUBJECTS]
    intake = (data.get("pref_intake") or "").strip()[:40]
    prefs = {"countries": countries, "subjects": subjects, "intake": intake}

    ref_raw = (data.get("reference_date") or "").strip()
    ref = parse_date(ref_raw) if ref_raw else date.today()
    if ref is None:
        errors.append("The 'check as of' date must be a valid date.")
        ref = date.today()

    title = (data.get("title") or "").strip()[:MAX_TITLE_LENGTH]
    return program_ids, prefs, ref, title, errors


def evaluate(profile, program_ids, prefs, ref):
    """Run the engine. Returns (items, skipped_ids)."""
    programs = load_programs(program_ids)
    found = {p["id"] for p in programs}
    skipped = [i for i in program_ids if str(i) not in found]
    return run_check(profile, programs, prefs, ref), skipped


# ----------------------------------------------------------------------------
# Reports: save / list / get / refresh / delete
# ----------------------------------------------------------------------------
def count_reports(student_id):
    return get_db().checker_reports.count_documents({"student_id": student_id})


def save_report(student_id, title, program_ids, prefs, ref, profile):
    items, _ = evaluate(profile, program_ids, prefs, ref)
    if not items:
        return None
    now = utcnow()
    doc = {
        "student_id": student_id,
        "title": title or f"Match report {now.strftime('%d %b %Y')}",
        "program_ids": [i["program_id"] for i in items],
        "preferences": prefs,
        "reference_date": ref.isoformat(),
        "items": items,
        "profile_version": profile_version(profile),
        "engine_version": ENGINE_VERSION,
        "created_at": now,
        "refreshed_at": now,
        "updated_at": now,
    }
    return str(get_db().checker_reports.insert_one(doc).inserted_id)


def list_reports(student_id):
    docs = get_db().checker_reports.find({"student_id": student_id}).sort("updated_at", -1)
    return [report_to_public(d) for d in docs]


def get_report(report_id, student_id):
    """Ownership is part of the query, so a student can never open another's report."""
    oid = _oid(report_id)
    if not oid:
        return None
    doc = get_db().checker_reports.find_one({"_id": oid, "student_id": student_id})
    return report_to_public(doc) if doc else None


def delete_report(report_id, student_id):
    oid = _oid(report_id)
    if not oid:
        return False
    res = get_db().checker_reports.delete_one({"_id": oid, "student_id": student_id})
    return res.deleted_count > 0


def refresh_report(report, profile):
    """Re-run the SAME selection against today's profile and program records.
    Programs that were deleted or archived are dropped. Returns (ok, dropped_names)."""
    ref = date.today()
    items, skipped = evaluate(profile, report["program_ids"], report["preferences"], ref)
    if not items:
        return False, skipped
    dropped = [i["program_name"] for i in report["items"] if i["program_id"] in skipped]
    now = utcnow()
    get_db().checker_reports.update_one(
        {"_id": ObjectId(report["id"]), "student_id": report["student_id"]},
        {"$set": {
            "items": items,
            "program_ids": [i["program_id"] for i in items],
            "reference_date": ref.isoformat(),
            "profile_version": profile_version(profile),
            "engine_version": ENGINE_VERSION,
            "refreshed_at": now,
            "updated_at": now,
        }},
    )
    return True, dropped


# ----------------------------------------------------------------------------
# Staleness: a report is stale when anything it was built from has changed
# ----------------------------------------------------------------------------
def _programs_by_id(program_ids):
    docs = get_db().programs.find({"_id": {"$in": _oids(program_ids)}})
    return {str(d["_id"]): annotate_program(d) for d in docs}


def stale_reasons(report, profile, programs_map):
    reasons = []
    if report.get("engine_version") != ENGINE_VERSION:
        reasons.append("The checker rules were updated.")
    if report.get("profile_version") != profile_version(profile):
        reasons.append("Your profile changed (CGPA, degree, courses, interests or test details).")
    for item in report["items"]:
        program = programs_map.get(item["program_id"])
        if not program:
            reasons.append(f"'{item['program_name']}' was removed from the directory.")
        elif program.get("status") != "published":
            reasons.append(f"'{item['program_name']}' is no longer published.")
        elif rule_version(program) != item["rule_version"]:
            reasons.append(f"The published requirements of '{item['program_name']}' changed.")
    return reasons


def attach_staleness(reports, profile):
    """Adds report['stale_reasons'] / report['is_stale'] using ONE program query."""
    all_ids = {i["program_id"] for r in reports for i in r["items"]}
    programs_map = _programs_by_id(all_ids) if all_ids else {}
    for report in reports:
        report["stale_reasons"] = stale_reasons(report, profile, programs_map)
        report["is_stale"] = bool(report["stale_reasons"])
    return reports


# ----------------------------------------------------------------------------
# Admin insights (aggregate only - no individual student data is exposed)
# ----------------------------------------------------------------------------
def admin_insights():
    db = get_db()
    most_checked = list(db.checker_reports.aggregate([
        {"$unwind": "$items"},
        {"$group": {
            "_id": "$items.program_id",
            "name": {"$first": "$items.program_name"},
            "institution": {"$first": "$items.institution_name"},
            "checks": {"$sum": 1},
            "all_met": {"$sum": {"$cond": [{"$eq": ["$items.hard_summary.group", 0]}, 1, 0]}},
            "needs_confirmation": {"$sum": {"$cond": [{"$eq": ["$items.hard_summary.group", 1]}, 1, 0]}},
            "not_met": {"$sum": {"$cond": [{"$eq": ["$items.hard_summary.group", 2]}, 1, 0]}},
        }},
        {"$sort": {"checks": -1}},
        {"$limit": 10},
    ]))
    gaps = []
    for doc in db.programs.find({"status": "published"}).sort("program_name", 1):
        program = annotate_program(doc)
        found = program_data_gaps(program)
        if found:
            gaps.append({"id": program["id"], "program_name": program["program_name"],
                         "institution_name": program["institution_name"], "gaps": found})
    return {
        "total_reports": db.checker_reports.count_documents({}),
        "students_using": len(db.checker_reports.distinct("student_id")),
        "most_checked": most_checked,
        "programs_with_gaps": gaps,
    }
