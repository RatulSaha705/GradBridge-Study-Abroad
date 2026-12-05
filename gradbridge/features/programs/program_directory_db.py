import re
from datetime import datetime
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .program_constants import (
    APPROVED_DESTINATIONS,
    APPROVED_IT_SUBJECTS,
    PROGRAM_DEGREE_LEVELS,
    GRE_POLICIES,
    TUITION_CURRENCIES,
    TUITION_PERIODS,
    EQ_CONVERTED,
    EQ_CONFIRM,
    EQ_UNKNOWN,
    PROGRAM_SORT_OPTIONS,
    clean_or_unknown,
)


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def _oid(value):
    return ObjectId(str(value)) if ObjectId.is_valid(str(value)) else None


def to_public(doc: dict) -> dict:
    """Mongo document -> JSON/template friendly dict (adds 'id', drops '_id')."""
    if not doc:
        return doc
    out = {}
    for key, value in doc.items():
        if key == "_id":
            out["id"] = str(value)
        elif isinstance(value, ObjectId):
            out[key] = str(value)
        elif isinstance(value, datetime):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


def _num(value, label, low, high, errors):
    """Optional number; blank means 'not published' and is stored as None."""
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        errors.append(f"{label} must be a number.")
        return None
    if not low <= number <= high:
        errors.append(f"{label} must be between {low} and {high}.")
        return None
    return number


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        value = value.split(",")
    return [str(v).strip() for v in value if str(v).strip()]


def _truthy(value):
    return value in (True, "1", "on", "true", "True", "yes")


# ----------------------------------------------------------------------------
# Institutions
# ----------------------------------------------------------------------------
def parse_institution(data: dict, exclude_id: str = ""):
    name = (data.get("name") or "").strip()
    country = (data.get("country") or "").strip()
    website = (data.get("website") or "").strip()
    errors = []

    if not name:
        errors.append("Institution name is required.")
    if country not in APPROVED_DESTINATIONS:
        errors.append("Country must be USA, Canada, Australia, or Germany.")
    if website and not website.lower().startswith(("http://", "https://")):
        errors.append("Website must start with http:// or https://.")

    if name and country in APPROVED_DESTINATIONS:
        dup = get_db().institutions.find_one({"name": name, "country": country})
        if dup and str(dup["_id"]) != exclude_id:
            errors.append("This institution already exists in that country.")

    clean = {
        "name": name,
        "country": country,
        "city": clean_or_unknown(data.get("city")),
        "website": website,
    }
    return clean, errors


def create_institution(clean: dict, created_by: str) -> str:
    now = utcnow()
    doc = dict(clean, created_by=created_by, created_at=now, updated_at=now)
    return str(get_db().institutions.insert_one(doc).inserted_id)


def get_institution_by_id(institution_id: str):
    oid = _oid(institution_id)
    doc = get_db().institutions.find_one({"_id": oid}) if oid else None
    return to_public(doc) if doc else None


def list_institutions(country: str = ""):
    query = {"country": country} if country else {}
    docs = get_db().institutions.find(query).sort("name", 1)
    return [to_public(d) for d in docs]


def update_institution(institution_id: str, clean: dict, updated_by: str):
    db = get_db()
    db.institutions.update_one(
        {"_id": ObjectId(institution_id)},
        {"$set": dict(clean, updated_by=updated_by, updated_at=utcnow())},
    )
    # keep the denormalised copy inside each program in sync
    db.programs.update_many(
        {"institution_id": institution_id},
        {"$set": {"institution_name": clean["name"], "country": clean["country"]}},
    )


def count_programs_for_institution(institution_id: str) -> int:
    return get_db().programs.count_documents({"institution_id": institution_id})


def delete_institution(institution_id: str):
    get_db().institutions.delete_one({"_id": ObjectId(institution_id)})


# ----------------------------------------------------------------------------
# Programs - validation / normalisation
# ----------------------------------------------------------------------------
def equivalence_status(doc: dict) -> str:
    """Spec: universal CGPA/ECTS conversion; ambiguity -> institutional confirmation."""
    if doc.get("equivalence_ambiguous"):
        return EQ_CONFIRM
    if doc.get("min_cgpa_4") is not None:
        return EQ_CONVERTED
    if doc.get("original_grade_requirement"):
        return EQ_CONFIRM
    return EQ_UNKNOWN


def parse_program(data: dict, exclude_id: str = ""):
    errors = []
    name = (data.get("program_name") or "").strip()
    degree_level = (data.get("degree_level") or "").strip()
    source_url = (data.get("source_url") or "").strip()
    institution = get_institution_by_id(data.get("institution_id") or "")

    if not name:
        errors.append("Program name is required.")
    if not institution:
        errors.append("Choose an existing institution.")
    if degree_level not in PROGRAM_DEGREE_LEVELS:
        errors.append("Degree level must be Master's or PhD.")
    if not source_url.lower().startswith(("http://", "https://")):
        errors.append("An official source link (http/https) is required.")

    requested = _as_list(data.get("subject_tags"))
    tags = [t for t in requested if t in APPROVED_IT_SUBJECTS]
    if len(tags) != len(requested):
        errors.append("Only approved IT subjects are allowed.")
    if not tags:
        errors.append("Select at least one approved IT subject.")

    gre_policy = (data.get("gre_policy") or "Unknown").strip()
    currency = (data.get("tuition_currency") or "Unknown").strip()
    period = (data.get("tuition_period") or "Unknown").strip()
    if gre_policy not in GRE_POLICIES:
        errors.append("GRE policy must be Required, Optional, Not accepted, or Unknown.")
    if currency not in TUITION_CURRENCIES:
        errors.append("Tuition currency must be USD, CAD, AUD, EUR, or Unknown.")
    if period not in TUITION_PERIODS:
        errors.append("Tuition period must be Per year, Per semester, Total program, or Unknown.")

    clean = {
        "program_name": name,
        "institution_id": institution["id"] if institution else "",
        "institution_name": institution["name"] if institution else "",
        "country": institution["country"] if institution else "",
        "degree_level": degree_level,
        "subject_tags": tags,
        "intake": clean_or_unknown(data.get("intake")),
        "entry_requirements": (data.get("entry_requirements") or "").strip(),
        "original_grade_requirement": (data.get("original_grade_requirement") or "").strip(),
        "min_cgpa_4": _num(data.get("min_cgpa_4"), "Minimum CGPA (4.0 scale)", 0, 4, errors),
        "equivalence_ambiguous": _truthy(data.get("equivalence_ambiguous")),
        "ielts_min": _num(data.get("ielts_min"), "IELTS minimum", 0, 9, errors),
        "gre_policy": gre_policy,
        "gre_min": _num(data.get("gre_min"), "GRE minimum", 260, 340, errors),
        "test_validity_years": _num(data.get("test_validity_years"), "Test validity (years)", 0, 10, errors),
        "prerequisite_subjects": _as_list(data.get("prerequisite_subjects")),
        "tuition_amount": _num(data.get("tuition_amount"), "Tuition amount", 0, 10_000_000, errors),
        "tuition_currency": currency,
        "tuition_period": period,
        "source_url": source_url,
        "last_verification_date": clean_or_unknown(data.get("last_verification_date")),
    }

    if institution and name and degree_level in PROGRAM_DEGREE_LEVELS:
        dup = get_db().programs.find_one({
            "program_name": name,
            "institution_id": institution["id"],
            "degree_level": degree_level,
            "intake": clean["intake"],
        })
        if dup and str(dup["_id"]) != exclude_id:
            errors.append("This program already exists for that institution, degree and intake.")
    return clean, errors


# ----------------------------------------------------------------------------
# Programs - CRUD
# ----------------------------------------------------------------------------
def annotate_program(doc: dict) -> dict:
    if not doc:
        return doc
    out = to_public(doc)
    out["equivalence_status"] = equivalence_status(doc)
    return out


def create_program(clean: dict, created_by: str) -> str:
    now = utcnow()
    doc = dict(clean, status="published", created_by=created_by,
               created_at=now, updated_at=now)
    return str(get_db().programs.insert_one(doc).inserted_id)


def get_program_by_id(program_id: str):
    oid = _oid(program_id)
    doc = get_db().programs.find_one({"_id": oid}) if oid else None
    return annotate_program(doc) if doc else None


def update_program(program_id: str, clean: dict, updated_by: str):
    get_db().programs.update_one(
        {"_id": ObjectId(program_id)},
        {"$set": dict(clean, updated_by=updated_by, updated_at=utcnow())},
    )


def set_program_status(program_id: str, status: str):
    get_db().programs.update_one(
        {"_id": ObjectId(program_id)},
        {"$set": {"status": status, "updated_at": utcnow()}},
    )


def delete_program(program_id: str):
    db = get_db()
    db.programs.delete_one({"_id": ObjectId(program_id)})
    db.saved_programs.delete_many({"program_id": program_id})


def search_programs(q="", country="", degree_level="", subject="",
                    intake="", gre_policy="", sort_by="name_asc"):
    query = {"status": "published"}
    if country:
        query["country"] = country
    if degree_level:
        query["degree_level"] = degree_level
    if subject:
        query["subject_tags"] = subject
    if gre_policy:
        query["gre_policy"] = gre_policy
    if intake:
        query["intake"] = {"$regex": re.escape(intake), "$options": "i"}
    if q:
        safe = re.escape(q)
        query["$or"] = [
            {"program_name": {"$regex": safe, "$options": "i"}},
            {"institution_name": {"$regex": safe, "$options": "i"}},
            {"subject_tags": {"$regex": safe, "$options": "i"}},
        ]
    sort_spec = PROGRAM_SORT_OPTIONS.get(sort_by, PROGRAM_SORT_OPTIONS["name_asc"])
    docs = get_db().programs.find(query).sort(sort_spec)
    return [annotate_program(d) for d in docs]


def get_all_programs_for_admin(status_filter: str = ""):
    query = {"status": status_filter} if status_filter in ("published", "archived") else {}
    docs = get_db().programs.find(query).sort("updated_at", -1)
    return [annotate_program(d) for d in docs]


# ----------------------------------------------------------------------------
# Students saving programs
# ----------------------------------------------------------------------------
def get_saved_ids(student_id: str) -> set:
    rows = get_db().saved_programs.find({"student_id": student_id}, {"program_id": 1})
    return {r["program_id"] for r in rows}


def save_program(student_id: str, program_id: str) -> bool:
    """True if newly saved, False if it was already saved."""
    col = get_db().saved_programs
    if col.find_one({"student_id": student_id, "program_id": program_id}):
        return False
    col.insert_one({"student_id": student_id, "program_id": program_id,
                    "created_at": utcnow()})
    return True


def unsave_program(student_id: str, program_id: str) -> bool:
    res = get_db().saved_programs.delete_one(
        {"student_id": student_id, "program_id": program_id})
    return res.deleted_count > 0


def get_saved_programs(student_id: str):
    ids = [_oid(i) for i in get_saved_ids(student_id)]
    ids = [i for i in ids if i]
    if not ids:
        return []
    docs = get_db().programs.find({"_id": {"$in": ids}}).sort("program_name", 1)
    return [annotate_program(d) for d in docs]
