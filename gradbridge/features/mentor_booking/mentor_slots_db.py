from datetime import datetime, timedelta
from bson import ObjectId
from pymongo import ReturnDocument
from ...db import get_db
from ...auth_utils import utcnow
from .mentor_booking_constants import (
    format_slot_display,
    infer_mentor_country,
    get_country_style,
)


def annotate_slot(slot: dict) -> dict:
    if not slot:
        return slot
    slot["_id_str"] = str(slot["_id"])
    disp = format_slot_display(slot["start_utc"], slot["end_utc"])
    slot.update(disp)
    slot["is_past"] = slot["start_utc"] <= utcnow()
    return slot


def find_overlapping_slot(
    mentor_id: str,
    start_utc: datetime,
    end_utc: datetime,
    exclude_slot_id: str | None = None,
) -> dict | None:
    """Check if an open or booked slot overlaps [start_utc, end_utc) for this mentor."""
    query = {
        "mentor_id": mentor_id,
        "status": {"$in": ["open", "booked"]},
        "start_utc": {"$lt": end_utc},
        "end_utc": {"$gt": start_utc},
    }
    if exclude_slot_id and ObjectId.is_valid(exclude_slot_id):
        query["_id"] = {"$ne": ObjectId(exclude_slot_id)}
    existing = get_db().mentor_slots.find_one(query)
    return annotate_slot(existing) if existing else None


def create_mentor_slot(
    mentor_doc: dict,
    start_utc: datetime,
    duration_minutes: int,
    topics: list[str],
    meeting_link: str = "",
) -> tuple[dict | None, str | None]:
    """Create a single future open slot after validating past-time and overlap."""
    now = utcnow()
    if start_utc <= now:
        return None, "Pick a future time."
    end_utc = start_utc + timedelta(minutes=duration_minutes)
    mentor_id = str(mentor_doc["_id"])

    overlap = find_overlapping_slot(mentor_id, start_utc, end_utc)
    if overlap:
        return None, f"This overlaps your {overlap['start_label']} slot."

    country = infer_mentor_country(mentor_doc)
    doc = {
        "mentor_id": mentor_id,
        "mentor_name": mentor_doc.get("name", "Mentor"),
        "mentor_email": mentor_doc.get("email", ""),
        "mentor_country": country,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "duration_minutes": duration_minutes,
        "topics": topics,
        "meeting_link": meeting_link.strip(),
        "status": "open",  # open | booked | withdrawn
        "booked_by_id": None,
        "booked_by_name": None,
        "booked_topic": None,
        "created_at": now,
        "updated_at": now,
    }
    res = get_db().mentor_slots.insert_one(doc)
    doc["_id"] = res.inserted_id
    return annotate_slot(doc), None


def update_mentor_slot(
    slot_id: str,
    mentor_id: str,
    start_utc: datetime | None,
    duration_minutes: int | None,
    topics: list[str],
    meeting_link: str = "",
) -> tuple[dict | None, str | None]:
    """Update an existing slot. Booked slots keep date/time locked."""
    if not ObjectId.is_valid(slot_id):
        return None, "Slot not found."
    col = get_db().mentor_slots
    slot = col.find_one({"_id": ObjectId(slot_id), "mentor_id": mentor_id})
    if not slot:
        return None, "Slot not found."
    if slot["status"] == "withdrawn":
        return None, "Withdrawn slots cannot be edited."

    updates = {
        "topics": topics,
        "meeting_link": meeting_link.strip(),
        "updated_at": utcnow(),
    }

    if slot["status"] == "open" and start_utc and duration_minutes:
        if start_utc <= utcnow():
            return None, "Pick a future time."
        end_utc = start_utc + timedelta(minutes=duration_minutes)
        overlap = find_overlapping_slot(mentor_id, start_utc, end_utc, exclude_slot_id=slot_id)
        if overlap:
            return None, f"This overlaps your {overlap['start_label']} slot."
        updates["start_utc"] = start_utc
        updates["end_utc"] = end_utc
        updates["duration_minutes"] = duration_minutes

    updated = col.find_one_and_update(
        {"_id": ObjectId(slot_id), "mentor_id": mentor_id},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    return annotate_slot(updated), None


def withdraw_mentor_slot(slot_id: str, mentor_id: str) -> dict | None:
    """Mark a slot as withdrawn. Returns the updated slot document."""
    if not ObjectId.is_valid(slot_id):
        return None
    updated = get_db().mentor_slots.find_one_and_update(
        {"_id": ObjectId(slot_id), "mentor_id": mentor_id, "status": {"$in": ["open", "booked"]}},
        {"$set": {"status": "withdrawn", "updated_at": utcnow()}},
        return_document=ReturnDocument.AFTER,
    )
    return annotate_slot(updated) if updated else None


def get_slot_by_id(slot_id: str) -> dict | None:
    if not ObjectId.is_valid(slot_id):
        return None
    doc = get_db().mentor_slots.find_one({"_id": ObjectId(slot_id)})
    return annotate_slot(doc) if doc else None


def get_mentor_slots_in_range(
    mentor_id: str,
    start_utc: datetime,
    end_utc: datetime,
    include_withdrawn: bool = True,
) -> list[dict]:
    query = {
        "mentor_id": mentor_id,
        "start_utc": {"$gte": start_utc, "$lt": end_utc},
    }
    if not include_withdrawn:
        query["status"] = {"$in": ["open", "booked"]}
    docs = list(get_db().mentor_slots.find(query).sort("start_utc", 1))
    return [annotate_slot(d) for d in docs]


def get_open_slots_for_mentor(mentor_id: str) -> list[dict]:
    docs = list(
        get_db().mentor_slots.find({
            "mentor_id": mentor_id,
            "status": "open",
            "start_utc": {"$gt": utcnow()},
        }).sort("start_utc", 1)
    )
    return [annotate_slot(d) for d in docs]


def reserve_slot_atomically(
    slot_id: str,
    student_id: str,
    student_name: str,
    topic: str,
    expected_mentor_id: str | None = None,
) -> dict | None:
    """
    ATOMIC slot reservation using MongoDB find_one_and_update.
    Guarantees only one concurrent student request can claim an open future slot.
    Returns the reserved slot doc, or None if already booked/withdrawn/past.
    """
    if not ObjectId.is_valid(slot_id):
        return None
    query = {
        "_id": ObjectId(slot_id),
        "status": "open",
        "start_utc": {"$gt": utcnow()},
    }
    if expected_mentor_id:
        query["mentor_id"] = expected_mentor_id

    reserved = get_db().mentor_slots.find_one_and_update(
        query,
        {
            "$set": {
                "status": "booked",
                "booked_by_id": student_id,
                "booked_by_name": student_name,
                "booked_topic": topic,
                "updated_at": utcnow(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return annotate_slot(reserved) if reserved else None


def release_slot_to_open(slot_id: str) -> dict | None:
    """Return a previously booked future slot back to 'open' status."""
    if not ObjectId.is_valid(slot_id):
        return None
    released = get_db().mentor_slots.find_one_and_update(
        {
            "_id": ObjectId(slot_id),
            "status": "booked",
            "start_utc": {"$gt": utcnow()},
        },
        {
            "$set": {
                "status": "open",
                "booked_by_id": None,
                "booked_by_name": None,
                "booked_topic": None,
                "updated_at": utcnow(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return annotate_slot(released) if released else None


def list_verified_mentors_with_slot_summary(
    q: str = "",
    country: str = "",
    topic: str = "",
    has_slots_this_week: bool = False,
) -> list[dict]:
    """Return all active verified mentors enriched with open slot counts and next slot."""
    db = get_db()
    now = utcnow()
    week_ahead = now + timedelta(days=7)

    mentors = list(
        db.users.find({
            "role": "mentor",
            "is_verified": True,
            "is_active": {"$ne": False},
        }).sort("name", 1)
    )

    open_slots = list(
        db.mentor_slots.find({
            "status": "open",
            "start_utc": {"$gt": now},
        }).sort("start_utc", 1)
    )
    slots_by_mentor: dict[str, list[dict]] = {}
    for s in open_slots:
        slots_by_mentor.setdefault(s["mentor_id"], []).append(annotate_slot(s))

    q_l = q.strip().lower()
    topic_l = topic.strip().lower()
    results = []

    for m in mentors:
        mid = str(m["_id"])
        prof = m.get("profile") or {}
        m_country = infer_mentor_country(m)
        m_style = get_country_style(m_country)

        raw_exp = prof.get("expertise") or []
        if isinstance(raw_exp, str):
            expertise_list = [x.strip() for x in raw_exp.split(",") if x.strip()]
        else:
            expertise_list = [str(x).strip() for x in raw_exp if str(x).strip()]

        m_slots = slots_by_mentor.get(mid, [])
        week_slots = [s for s in m_slots if s["start_utc"] <= week_ahead]

        # Collect all topics from profile + open slots
        all_topics = list(dict.fromkeys(
            expertise_list + [t for s in m_slots for t in (s.get("topics") or [])]
        ))

        if country and m_country.lower() != country.lower():
            continue
        if has_slots_this_week and not week_slots:
            continue
        if topic_l and not any(topic_l in t.lower() for t in all_topics):
            continue
        if q_l:
            hay = " ".join([
                m.get("name", ""),
                prof.get("university", ""),
                prof.get("study_abroad_background", ""),
                m_country,
                " ".join(all_topics),
            ]).lower()
            if q_l not in hay:
                continue

        name_parts = (m.get("name") or "M").split()
        initials = (name_parts[0][0] + (name_parts[1][0] if len(name_parts) > 1 else "")).upper()

        results.append({
            "_id_str": mid,
            "name": m.get("name", "Mentor"),
            "first_name": name_parts[0] if name_parts else "Mentor",
            "initials": initials,
            "email": m.get("email", ""),
            "university": prof.get("university", "Alumni Mentor"),
            "graduation_year": prof.get("graduation_year", ""),
            "background": prof.get("study_abroad_background", ""),
            "country": m_country,
            "country_style": m_style,
            "topics": all_topics[:4],
            "open_slots_count": len(m_slots),
            "week_slots_count": len(week_slots),
            "next_slot": m_slots[0] if m_slots else None,
        })

    # Mentors with open slots first
    results.sort(key=lambda x: (x["open_slots_count"] == 0, x["name"].lower()))
    return results