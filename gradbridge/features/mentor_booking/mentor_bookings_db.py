from bson import ObjectId
from pymongo import ReturnDocument
from ...db import get_db
from ...auth_utils import utcnow
from .mentor_booking_constants import format_slot_display, get_country_style
from .mentor_slots_db import (
    reserve_slot_atomically,
    release_slot_to_open,
    get_slot_by_id,
)


def annotate_booking(b: dict) -> dict:
    if not b:
        return b
    b["_id_str"] = str(b["_id"])
    start_utc = b.get("start_utc")
    end_utc = b.get("end_utc")
    if start_utc and end_utc:
        disp = format_slot_display(start_utc, end_utc)
        b.update(disp)
        b["is_past"] = end_utc <= utcnow()
    else:
        b.setdefault("month_short", "TBD")
        b.setdefault("day_num", "--")
        b.setdefault("date_label", "Unscheduled")
        b.setdefault("full_date_label", "Unscheduled")
        b.setdefault("time_range", "")
        b["is_past"] = False
    b["country_style"] = get_country_style(b.get("mentor_country", "USA"))
    return b

def create_booking_atomic(
    slot_id: str,
    student_doc: dict,
    topic: str,
    note: str = "",
) -> tuple[dict | None, str | None]:
    """
    Atomically reserve a slot and insert the authoritative MongoDB booking record.
    Prevents double booking under concurrent student requests.
    """
    student_id = str(student_doc["_id"])
    student_name = student_doc.get("name", "Student")
    student_prof = student_doc.get("profile") or {}

    reserved_slot = reserve_slot_atomically(slot_id, student_id, student_name, topic)
    if not reserved_slot:
        return None, "Someone booked this slot a moment ago. Pick another time."

    now = utcnow()
    booking_doc = {
        "slot_id": str(reserved_slot["_id"]),
        "mentor_id": reserved_slot["mentor_id"],
        "mentor_name": reserved_slot["mentor_name"],
        "mentor_email": reserved_slot.get("mentor_email", ""),
        "mentor_country": reserved_slot.get("mentor_country", "USA"),
        "student_id": student_id,
        "student_name": student_name,
        "student_email": student_doc.get("email", ""),
        "student_degree": student_prof.get("degree_level", ""),
        "start_utc": reserved_slot["start_utc"],
        "end_utc": reserved_slot["end_utc"],
        "duration_minutes": reserved_slot["duration_minutes"],
        "meeting_link": reserved_slot.get("meeting_link", ""),
        "topic": topic.strip() or "General mentoring",
        "note": note.strip(),
        "status": "confirmed",  # confirmed | cancelled
        "rescheduled": False,
        "reschedule_reason": "",
        "cancel_reason": "",
        "cancelled_by": None,
        # Student Google Calendar sync metadata (event IDs retained per user)
        "student_google_event_id": None,
        "student_sync_status": "not_synced",  # not_synced | synced | failed | removed
        "student_sync_error": "",
        # Mentor Google Calendar sync metadata
        "mentor_google_event_id": None,
        "mentor_sync_status": "not_synced",
        "mentor_sync_error": "",
        "created_at": now,
        "updated_at": now,
    }
    res = get_db().mentor_bookings.insert_one(booking_doc)
    booking_doc["_id"] = res.inserted_id
    return annotate_booking(booking_doc), None


def reschedule_booking_atomic(
    booking_id: str,
    student_id: str,
    new_slot_id: str,
    reason: str = "",
) -> tuple[dict | None, str | None]:
    """
    Order of operations (spec B4-P05):
    1. Reserve the new open slot atomically first.
    2. Only after securing the new slot, free the old slot and update the booking.
    """
    if not ObjectId.is_valid(booking_id):
        return None, "Booking not found."

    col = get_db().mentor_bookings
    booking = col.find_one({
        "_id": ObjectId(booking_id),
        "student_id": student_id,
        "status": "confirmed",
    })
    if not booking:
        return None, "Active booking not found."
    if booking["slot_id"] == new_slot_id:
        return None, "Please choose a different slot."

    new_slot = reserve_slot_atomically(
        new_slot_id,
        student_id,
        booking["student_name"],
        booking["topic"],
        expected_mentor_id=booking["mentor_id"],
    )
    if not new_slot:
        return None, "Someone booked that slot a moment ago. Your original booking is unchanged."

    old_slot_id = booking["slot_id"]
    release_slot_to_open(old_slot_id)

    updated = col.find_one_and_update(
        {"_id": ObjectId(booking_id)},
        {
            "$set": {
                "slot_id": str(new_slot["_id"]),
                "start_utc": new_slot["start_utc"],
                "end_utc": new_slot["end_utc"],
                "duration_minutes": new_slot["duration_minutes"],
                "meeting_link": new_slot.get("meeting_link", booking.get("meeting_link", "")),
                "rescheduled": True,
                "reschedule_reason": reason.strip(),
                "updated_at": utcnow(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return annotate_booking(updated), None


def cancel_booking(
    booking_id: str,
    actor_role: str,
    actor_id: str,
    reason: str = "",
    free_slot: bool = True,
) -> tuple[dict | None, str | None]:
    """Cancel a booking (by student or mentor). Optionally frees the slot back to open."""
    if not ObjectId.is_valid(booking_id):
        return None, "Booking not found."

    query = {"_id": ObjectId(booking_id), "status": "confirmed"}
    if actor_role == "student":
        query["student_id"] = actor_id
    elif actor_role == "mentor":
        query["mentor_id"] = actor_id

    updated = get_db().mentor_bookings.find_one_and_update(
        query,
        {
            "$set": {
                "status": "cancelled",
                "cancelled_by": actor_role,
                "cancel_reason": reason.strip(),
                "updated_at": utcnow(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        return None, "Booking not found or already cancelled."

    if free_slot:
        release_slot_to_open(updated["slot_id"])

    return annotate_booking(updated), None


def cancel_booking_by_slot_id(slot_id: str, reason: str = "Mentor withdrew the slot") -> dict | None:
    """Cancel the active booking tied to a withdrawn slot."""
    updated = get_db().mentor_bookings.find_one_and_update(
        {"slot_id": slot_id, "status": "confirmed"},
        {
            "$set": {
                "status": "cancelled",
                "cancelled_by": "mentor",
                "cancel_reason": reason,
                "updated_at": utcnow(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return annotate_booking(updated) if updated else None


def get_booking_by_id(booking_id: str) -> dict | None:
    if not ObjectId.is_valid(booking_id):
        return None
    doc = get_db().mentor_bookings.find_one({"_id": ObjectId(booking_id)})
    return annotate_booking(doc) if doc else None


def get_student_bookings(student_id: str) -> dict:
    """Return student bookings partitioned into upcoming, past, and cancelled."""
    docs = list(
        get_db().mentor_bookings.find({
            "student_id": student_id,
            "start_utc": {"$exists": True},
        }).sort("start_utc", 1)
    )
    now = utcnow()
    upcoming, past, cancelled = [], [], []
    for d in docs:
        b = annotate_booking(d)
        if b.get("status") == "cancelled":
            cancelled.append(b)
        elif b.get("end_utc") and b["end_utc"] <= now:
            past.append(b)
        else:
            upcoming.append(b)
    past.reverse()
    cancelled.reverse()
    return {"upcoming": upcoming, "past": past, "cancelled": cancelled}


def get_mentor_bookings(mentor_id: str) -> dict:
    """Return mentor bookings partitioned into upcoming, completed, and cancelled."""
    docs = list(
        get_db().mentor_bookings.find({
            "mentor_id": mentor_id,
            "start_utc": {"$exists": True},
        }).sort("start_utc", 1)
    )
    now = utcnow()
    upcoming, completed, cancelled = [], [], []
    for d in docs:
        b = annotate_booking(d)
        if b.get("status") == "cancelled":
            cancelled.append(b)
        elif b.get("end_utc") and b["end_utc"] <= now:
            completed.append(b)
        else:
            upcoming.append(b)
    completed.reverse()
    cancelled.reverse()
    return {"upcoming": upcoming, "completed": completed, "cancelled": cancelled}

def update_booking_calendar_sync(
    booking_id: str,
    side: str,  # "student" or "mentor"
    status: str,
    event_id: str | None = None,
    error_msg: str = "",
):
    """Persist Google Calendar event ID and sync state on the booking."""
    if not ObjectId.is_valid(booking_id):
        return
    prefix = "student" if side == "student" else "mentor"
    updates = {
        f"{prefix}_sync_status": status,
        f"{prefix}_sync_error": error_msg,
        "updated_at": utcnow(),
    }
    if event_id is not None:
        updates[f"{prefix}_google_event_id"] = event_id
    get_db().mentor_bookings.update_one(
        {"_id": ObjectId(booking_id)}, {"$set": updates}
    )