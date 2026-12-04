from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .scholarship_catalog_db import annotate_scholarship


def get_shortlisted_ids(student_id: str) -> set[str]:
    rows = get_db().scholarship_shortlists.find(
        {"student_id": student_id}, {"scholarship_id": 1}
    )
    return {row["scholarship_id"] for row in rows}


def toggle_shortlist(student_id: str, scholarship_id: str) -> bool:
    """Toggle shortlist state. Returns True if added, False if removed."""
    col = get_db().scholarship_shortlists
    existing = col.find_one({"student_id": student_id, "scholarship_id": scholarship_id})
    if existing:
        col.delete_one({"_id": existing["_id"]})
        return False
    col.insert_one({
        "student_id": student_id,
        "scholarship_id": scholarship_id,
        "created_at": utcnow(),
    })
    return True


def get_shortlisted_scholarships(student_id: str) -> list[dict]:
    ids = get_shortlisted_ids(student_id)
    if not ids:
        return []
    object_ids = [ObjectId(sid) for sid in ids if ObjectId.is_valid(sid)]
    docs = list(
        get_db().scholarships.find({"_id": {"$in": object_ids}}).sort("deadline", 1)
    )
    return [annotate_scholarship(d) for d in docs]