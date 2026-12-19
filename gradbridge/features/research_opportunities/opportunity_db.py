from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow

VALID_LEVELS = ("Master's", "PhD", "Master's / PhD")
VALID_OPPORTUNITY_STATUSES = ("Open", "Closed", "Archived")
VALID_EOI_STATUSES = ("Submitted", "Reviewed", "Declined", "Withdrawn")
VALID_EXTERNAL_PROGRESS = ("Saved", "Preparing", "Applied", "Closed")


def serialize_doc(doc):
    if not doc:
        return None
    doc["_id"] = str(doc["_id"])
    for field in ("created_at", "updated_at", "deadline"):
        if field in doc and hasattr(doc[field], "isoformat"):
            doc[field] = doc[field].isoformat()
    return doc


def create_professor_opportunity(professor_email, data):
    """Verified professor creates a Master's or PhD opening."""
    db = get_db()
    degree_level = data.get("degree_level", "").strip()
    if degree_level not in VALID_LEVELS:
        return None, f"degree_level must be one of: {', '.join(VALID_LEVELS)}"

    doc = {
        "source_type": "professor",
        "title": data.get("title", "").strip(),
        "subject": data.get("subject", "").strip(),
        "degree_level": degree_level,
        "institution": data.get("institution", "").strip(),
        "description": data.get("description", "").strip(),
        "funding_info": data.get("funding_info", "").strip(),
        "deadline": data.get("deadline", "").strip(),
        "posted_by_email": professor_email,
        "posted_by_name": data.get("posted_by_name", professor_email).strip(),
        "status": "Open",
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.research_opportunities.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc), None


def create_external_opportunity(admin_email, data):
    """Admin curates an external opening with official URL, deadline, funding, and dated source."""
    db = get_db()
    degree_level = data.get("degree_level", "").strip()
    if degree_level not in VALID_LEVELS:
        return None, f"degree_level must be one of: {', '.join(VALID_LEVELS)}"

    official_url = data.get("official_url", "").strip()
    dated_source = data.get("dated_source", "").strip()
    if not official_url or not dated_source:
        return None, "official_url and dated_source are required for external openings."

    doc = {
        "source_type": "external",
        "title": data.get("title", "").strip(),
        "subject": data.get("subject", "").strip(),
        "degree_level": degree_level,
        "institution": data.get("institution", "").strip(),
        "description": data.get("description", "").strip(),
        "funding_info": data.get("funding_info", "").strip(),
        "deadline": data.get("deadline", "").strip(),
        "official_url": official_url,
        "dated_source": dated_source,
        "posted_by_email": admin_email,
        "posted_by_name": "Admin Curated",
        "status": "Open",
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.research_opportunities.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc), None


def list_opportunities(source_type=None, degree_level=None, subject=None, status="Open"):
    db = get_db()
    query = {}
    if status and status != "All":
        query["status"] = status
    if source_type in ("professor", "external"):
        query["source_type"] = source_type
    if degree_level in VALID_LEVELS:
        query["degree_level"] = degree_level
    if subject:
        query["subject"] = {"$regex": subject, "$options": "i"}

    docs = list(db.research_opportunities.find(query).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]


def get_opportunity_by_id(opp_id):
    db = get_db()
    if not ObjectId.is_valid(opp_id):
        return None
    return serialize_doc(db.research_opportunities.find_one({"_id": ObjectId(opp_id)}))


def update_opportunity(opp_id, updates):
    db = get_db()
    if not ObjectId.is_valid(opp_id):
        return None
    allowed = {
        "title", "subject", "degree_level", "institution",
        "description", "funding_info", "deadline", "status",
        "official_url", "dated_source"
    }
    clean = {k: v for k, v in updates.items() if k in allowed}
    if "status" in clean and clean["status"] not in VALID_OPPORTUNITY_STATUSES:
        return None
    clean["updated_at"] = utcnow()
    res = db.research_opportunities.update_one({"_id": ObjectId(opp_id)}, {"$set": clean})
    if res.matched_count == 0:
        return None
    return serialize_doc(db.research_opportunities.find_one({"_id": ObjectId(opp_id)}))


# --- Student saved opportunities & external progress ---
def save_opportunity(student_email, opp_id, progress="Saved"):
    db = get_db()
    if not ObjectId.is_valid(opp_id):
        return None
    opp = db.research_opportunities.find_one({"_id": ObjectId(opp_id)})
    if not opp:
        return None

    existing = db.saved_opportunities.find_one({
        "student_email": student_email,
        "opportunity_id": opp_id
    })
    if existing:
        db.saved_opportunities.update_one(
            {"_id": existing["_id"]},
            {"$set": {"progress": progress, "updated_at": utcnow()}}
        )
        return serialize_doc(db.saved_opportunities.find_one({"_id": existing["_id"]}))

    doc = {
        "student_email": student_email,
        "opportunity_id": opp_id,
        "opportunity_title": opp["title"],
        "source_type": opp["source_type"],
        "progress": progress,
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.saved_opportunities.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc)


def get_student_saved_map(student_email):
    db = get_db()
    docs = list(db.saved_opportunities.find({"student_email": student_email}))
    return {d["opportunity_id"]: serialize_doc(d) for d in docs}


# --- Expression of Interest (for professor-posted openings) ---
def submit_expression_of_interest(student_email, opp_id, motivation, profile_snapshot=None):
    db = get_db()
    if not ObjectId.is_valid(opp_id):
        return None, "Invalid opportunity_id"
    opp = db.research_opportunities.find_one({"_id": ObjectId(opp_id)})
    if not opp:
        return None, "Opportunity not found"
    if opp.get("source_type") != "professor":
        return None, "Expressions of interest are only for participating professor openings. Use the official URL for external listings."
    if opp.get("status") != "Open":
        return None, "This opportunity is no longer open."

    existing = db.expressions_of_interest.find_one({
        "student_email": student_email,
        "opportunity_id": opp_id,
        "status": {"$in": ["Submitted", "Reviewed"]}
    })
    if existing:
        return None, "You already have an active expression of interest for this opening."

    doc = {
        "student_email": student_email,
        "opportunity_id": opp_id,
        "opportunity_title": opp["title"],
        "professor_email": opp["posted_by_email"],
        "motivation": motivation.strip(),
        "profile_snapshot": profile_snapshot if isinstance(profile_snapshot, dict) else {},
        "status": "Submitted",
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.expressions_of_interest.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc), None


def list_student_eois(student_email):
    db = get_db()
    docs = list(db.expressions_of_interest.find({"student_email": student_email}).sort("updated_at", -1))
    return [serialize_doc(d) for d in docs]


def list_professor_eois(professor_email):
    db = get_db()
    docs = list(db.expressions_of_interest.find({"professor_email": professor_email}).sort("updated_at", -1))
    return [serialize_doc(d) for d in docs]


def get_eoi_by_id(eoi_id):
    db = get_db()
    if not ObjectId.is_valid(eoi_id):
        return None
    return serialize_doc(db.expressions_of_interest.find_one({"_id": ObjectId(eoi_id)}))


def update_eoi_status(eoi_id, new_status):
    db = get_db()
    if not ObjectId.is_valid(eoi_id) or new_status not in VALID_EOI_STATUSES:
        return None
    res = db.expressions_of_interest.update_one(
        {"_id": ObjectId(eoi_id)},
        {"$set": {"status": new_status, "updated_at": utcnow()}}
    )
    if res.matched_count == 0:
        return None
    return serialize_doc(db.expressions_of_interest.find_one({"_id": ObjectId(eoi_id)}))