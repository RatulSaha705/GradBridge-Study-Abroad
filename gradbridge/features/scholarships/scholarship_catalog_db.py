import re
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .scholarship_constants import clean_or_unknown


def today_iso() -> str:
    return utcnow().strftime("%Y-%m-%d")


def annotate_scholarship(doc: dict) -> dict:
    """Attach computed is_expired flag and string id for templates/API."""
    if not doc:
        return doc
    deadline = (doc.get("deadline") or "").strip()
    doc["id"] = str(doc["_id"])
    doc["is_expired"] = bool(
        re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline) and deadline < today_iso()
    )
    return doc


def search_scholarships(
    q: str = "",
    destination: str = "",
    degree_level: str = "",
    subject_tag: str = "",
    funding_coverage: str = "",
    intake: str = "",
    include_expired: bool = False,
    sort_by: str = "deadline_asc",
):
    query = {"status": "published"}

    if not include_expired:
        query["$or"] = [
            {"deadline": {"$gte": today_iso()}},
            {"deadline": "Unknown"},
            {"deadline": ""},
        ]

    if destination:
        query["destination"] = destination

    if degree_level:
        if degree_level in ("Master's", "PhD"):
            query["degree_level"] = {"$in": [degree_level, "Master's & PhD"]}
        else:
            query["degree_level"] = degree_level

    if subject_tag:
        query["subject_tags"] = subject_tag

    if funding_coverage:
        query["funding_coverage"] = funding_coverage

    if intake:
        query["intake"] = {"$regex": re.escape(intake), "$options": "i"}

    if q:
        safe_q = re.escape(q)
        query["$and"] = query.get("$and", []) + [
            {
                "$or": [
                    {"title": {"$regex": safe_q, "$options": "i"}},
                    {"institution": {"$regex": safe_q, "$options": "i"}},
                    {"subject_tags": {"$regex": safe_q, "$options": "i"}},
                    {"funding_coverage": {"$regex": safe_q, "$options": "i"}},
                ]
            }
        ]

    sort_map = {
        "deadline_asc": [("deadline", 1), ("title", 1)],
        "deadline_desc": [("deadline", -1), ("title", 1)],
        "verified_desc": [("last_verification_date", -1), ("title", 1)],
        "title_asc": [("title", 1)],
    }
    sort_spec = sort_map.get(sort_by, sort_map["deadline_asc"])

    docs = list(get_db().scholarships.find(query).sort(sort_spec))
    return [annotate_scholarship(d) for d in docs]


def get_scholarship_by_id(scholarship_id: str):
    try:
        doc = get_db().scholarships.find_one({"_id": ObjectId(scholarship_id)})
    except Exception:
        return None
    return annotate_scholarship(doc) if doc else None


def create_scholarship(data: dict, created_by_email: str):
    now = utcnow()
    doc = {
        "title": data["title"].strip(),
        "destination": data["destination"],
        "institution": clean_or_unknown(data.get("institution")),
        "intake": clean_or_unknown(data.get("intake")),
        "degree_level": data["degree_level"],
        "subject_tags": data.get("subject_tags") or [],
        "funding_coverage": clean_or_unknown(data.get("funding_coverage")),
        "nationality_restrictions": clean_or_unknown(data.get("nationality_restrictions")),
        "deadline": clean_or_unknown(data.get("deadline")),
        "deadline_timezone": clean_or_unknown(data.get("deadline_timezone")),
        "official_url": data.get("official_url", "").strip(),
        "last_verification_date": clean_or_unknown(data.get("last_verification_date")),
        "notes": (data.get("notes") or "").strip(),
        "status": "published",
        "created_by": created_by_email,
        "created_at": now,
        "updated_at": now,
    }
    res = get_db().scholarships.insert_one(doc)
    return str(res.inserted_id)

def get_all_scholarships_for_admin(status_filter: str = ""):
    query = {"status": status_filter} if status_filter in ("published", "archived") else {}
    docs = list(get_db().scholarships.find(query).sort("updated_at", -1))
    return [annotate_scholarship(d) for d in docs]


def update_scholarship(scholarship_id: str, data: dict, updated_by_email: str):
    update_fields = {
        "title": data["title"].strip(),
        "destination": data["destination"],
        "institution": clean_or_unknown(data.get("institution")),
        "intake": clean_or_unknown(data.get("intake")),
        "degree_level": data["degree_level"],
        "subject_tags": data.get("subject_tags") or [],
        "funding_coverage": clean_or_unknown(data.get("funding_coverage")),
        "nationality_restrictions": clean_or_unknown(data.get("nationality_restrictions")),
        "deadline": clean_or_unknown(data.get("deadline")),
        "deadline_timezone": clean_or_unknown(data.get("deadline_timezone")),
        "official_url": data.get("official_url", "").strip(),
        "last_verification_date": clean_or_unknown(data.get("last_verification_date")),
        "notes": (data.get("notes") or "").strip(),
        "updated_by": updated_by_email,
        "updated_at": utcnow(),
    }
    get_db().scholarships.update_one(
        {"_id": ObjectId(scholarship_id)}, {"$set": update_fields}
    )


def set_scholarship_status(scholarship_id: str, status: str):
    get_db().scholarships.update_one(
        {"_id": ObjectId(scholarship_id)},
        {"$set": {"status": status, "updated_at": utcnow()}},
    )