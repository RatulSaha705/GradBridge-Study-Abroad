from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .scholarship_constants import clean_or_unknown
from .scholarship_catalog_db import create_scholarship, today_iso


def create_suggestion(data: dict, mentor_user: dict):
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
        "last_verification_date": clean_or_unknown(data.get("last_verification_date") or today_iso()),
        "notes": (data.get("notes") or "").strip(),
        "status": "pending",
        "suggested_by_id": str(mentor_user["_id"]),
        "suggested_by_name": mentor_user["name"],
        "suggested_by_email": mentor_user["email"],
        "review_note": "",
        "approved_scholarship_id": None,
        "created_at": now,
        "updated_at": now,
    }
    res = get_db().scholarship_suggestions.insert_one(doc)
    return str(res.inserted_id)


def get_suggestions_by_mentor(mentor_id: str):
    docs = list(
        get_db().scholarship_suggestions.find({"suggested_by_id": mentor_id}).sort("created_at", -1)
    )
    for d in docs:
        d["id"] = str(d["_id"])
    return docs


def get_pending_suggestions():
    docs = list(
        get_db().scholarship_suggestions.find({"status": "pending"}).sort("created_at", -1)
    )
    for d in docs:
        d["id"] = str(d["_id"])
    return docs


def approve_suggestion(suggestion_id: str, admin_email: str):
    col = get_db().scholarship_suggestions
    suggestion = col.find_one({"_id": ObjectId(suggestion_id), "status": "pending"})
    if not suggestion:
        return None

    new_scholarship_id = create_scholarship(suggestion, created_by_email=admin_email)
    col.update_one(
        {"_id": suggestion["_id"]},
        {
            "$set": {
                "status": "approved",
                "approved_scholarship_id": new_scholarship_id,
                "reviewed_by": admin_email,
                "updated_at": utcnow(),
            }
        },
    )
    return suggestion["title"]


def reject_suggestion(suggestion_id: str, admin_email: str, review_note: str = ""):
    col = get_db().scholarship_suggestions
    suggestion = col.find_one({"_id": ObjectId(suggestion_id), "status": "pending"})
    if not suggestion:
        return None

    col.update_one(
        {"_id": suggestion["_id"]},
        {
            "$set": {
                "status": "rejected",
                "review_note": review_note.strip(),
                "reviewed_by": admin_email,
                "updated_at": utcnow(),
            }
        },
    )
    return suggestion["title"]