from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow

# Configurable cap: max active (Pending + Accepted) requests per student
DEFAULT_MAX_ACTIVE_REQUESTS = 5
VALID_STATUSES = ("Pending", "Accepted", "Declined", "Withdrawn", "Closed")


def serialize_doc(doc):
    if not doc:
        return None
    doc["_id"] = str(doc["_id"])
    for field in ("created_at", "updated_at", "outreach_date"):
        if field in doc and hasattr(doc[field], "isoformat"):
            doc[field] = doc[field].isoformat()
    if "messages" in doc and isinstance(doc["messages"], list):
        for msg in doc["messages"]:
            if "sent_at" in msg and hasattr(msg["sent_at"], "isoformat"):
                msg["sent_at"] = msg["sent_at"].isoformat()
    return doc


def is_blocked(user_a_email, user_b_email):
    """Returns True if either user has blocked the other."""
    db = get_db()
    return db.user_blocks.find_one({
        "$or": [
            {"blocker_email": user_a_email, "blocked_email": user_b_email},
            {"blocker_email": user_b_email, "blocked_email": user_a_email}
        ]
    }) is not None


def block_user(blocker_email, blocked_email, reason=""):
    db = get_db()
    existing = db.user_blocks.find_one({
        "blocker_email": blocker_email,
        "blocked_email": blocked_email
    })
    if existing:
        return serialize_doc(existing)

    doc = {
        "blocker_email": blocker_email,
        "blocked_email": blocked_email,
        "reason": reason.strip(),
        "created_at": utcnow()
    }
    res = db.user_blocks.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc)


def create_report(reporter_email, reported_email, request_id=None, reason=""):
    db = get_db()
    doc = {
        "reporter_email": reporter_email,
        "reported_email": reported_email,
        "request_id": request_id,
        "reason": reason.strip(),
        "status": "Open",
        "created_at": utcnow()
    }
    res = db.connection_reports.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc)


def get_reports(status=None):
    db = get_db()
    query = {"status": status} if status else {}
    docs = list(db.connection_reports.find(query).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]


def count_active_student_requests(student_email):
    db = get_db()
    return db.connection_requests.count_documents({
        "student_email": student_email,
        "status": {"$in": ["Pending", "Accepted"]}
    })


def has_active_request(student_email, professor_id):
    db = get_db()
    return db.connection_requests.find_one({
        "student_email": student_email,
        "professor_id": professor_id,
        "status": {"$in": ["Pending", "Accepted"]}
    }) is not None


def create_connection_request(
    student_email,
    professor_id,
    research_intro,
    shared_profile_fields,
    max_active=DEFAULT_MAX_ACTIVE_REQUESTS
):
    """Creates a connection request for a verified participating professor."""
    db = get_db()
    if not ObjectId.is_valid(professor_id):
        return None, "Invalid professor_id"

    prof = db.professors.find_one({"_id": ObjectId(professor_id)})
    if not prof:
        return None, "Professor not found"

    if prof.get("verification_status") != "Verified Faculty":
        return None, "This professor profile is unclaimed. Record external outreach manually instead."

    prof_email = prof.get("contact_email", "").strip()
    if prof_email and is_blocked(student_email, prof_email):
        return None, "Cannot send a request because one of the users has blocked the other."

    if has_active_request(student_email, professor_id):
        return None, "You already have an active (Pending or Accepted) request with this professor."

    if count_active_student_requests(student_email) >= max_active:
        return None, f"You have reached the maximum of {max_active} active connection requests."

    doc = {
        "student_email": student_email,
        "professor_id": professor_id,
        "professor_name": prof["name"],
        "professor_email": prof_email,
        "institution": prof["institution"],
        "research_intro": research_intro.strip(),
        "shared_profile_fields": shared_profile_fields if isinstance(shared_profile_fields, list) else [],
        "status": "Pending",
        "messages": [],
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.connection_requests.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc), None


def get_connection_request_by_id(request_id):
    db = get_db()
    if not ObjectId.is_valid(request_id):
        return None
    return serialize_doc(db.connection_requests.find_one({"_id": ObjectId(request_id)}))


def list_student_requests(student_email, status=None):
    db = get_db()
    query = {"student_email": student_email}
    if status:
        query["status"] = status
    docs = list(db.connection_requests.find(query).sort("updated_at", -1))
    return [serialize_doc(d) for d in docs]


def list_professor_requests(professor_email, status=None):
    db = get_db()
    query = {"professor_email": professor_email}
    if status:
        query["status"] = status
    docs = list(db.connection_requests.find(query).sort("updated_at", -1))
    return [serialize_doc(d) for d in docs]


def update_request_status(request_id, new_status):
    db = get_db()
    if not ObjectId.is_valid(request_id) or new_status not in VALID_STATUSES:
        return None
    res = db.connection_requests.update_one(
        {"_id": ObjectId(request_id)},
        {"$set": {"status": new_status, "updated_at": utcnow()}}
    )
    if res.matched_count == 0:
        return None
    return serialize_doc(db.connection_requests.find_one({"_id": ObjectId(request_id)}))


def add_thread_message(request_id, sender_email, sender_role, body):
    db = get_db()
    if not ObjectId.is_valid(request_id):
        return None, "Invalid request_id"

    req = db.connection_requests.find_one({"_id": ObjectId(request_id)})
    if not req:
        return None, "Connection request not found"
    if req.get("status") != "Accepted":
        return None, "Messages are only allowed on Accepted requests."
    if is_blocked(req["student_email"], req["professor_email"]):
        return None, "Messaging is disabled because one of the users is blocked."

    message = {
        "sender_email": sender_email,
        "sender_role": sender_role,
        "body": body.strip(),
        "sent_at": utcnow()
    }
    db.connection_requests.update_one(
        {"_id": ObjectId(request_id)},
        {
            "$push": {"messages": message},
            "$set": {"updated_at": utcnow()}
        }
    )
    return serialize_doc(db.connection_requests.find_one({"_id": ObjectId(request_id)})), None


# --- Manual external outreach (for unclaimed profiles) ---
def log_external_outreach(student_email, professor_id, contact_url, note="", status="Sent"):
    db = get_db()
    if not ObjectId.is_valid(professor_id):
        return None
    prof = db.professors.find_one({"_id": ObjectId(professor_id)})
    if not prof:
        return None

    doc = {
        "student_email": student_email,
        "professor_id": professor_id,
        "professor_name": prof["name"],
        "institution": prof["institution"],
        "contact_url": (contact_url or prof.get("official_url", "")).strip(),
        "note": note.strip(),
        "status": status.strip(),
        "outreach_date": utcnow(),
        "created_at": utcnow()
    }
    res = db.external_outreach_logs.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return serialize_doc(doc)


def list_external_outreach(student_email):
    db = get_db()
    docs = list(db.external_outreach_logs.find({"student_email": student_email}).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]