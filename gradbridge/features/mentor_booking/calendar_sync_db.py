from datetime import timedelta
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .mentor_booking_constants import mask_email


def get_google_token(user_id: str) -> dict | None:
    doc = get_db().google_calendar_tokens.find_one({"user_id": user_id})
    if doc:
        doc["masked_email"] = mask_email(doc.get("google_email", ""))
    return doc


def save_google_token(
    user_id: str,
    access_token: str,
    refresh_token: str | None,
    expires_in: int,
    google_email: str,
):
    now = utcnow()
    existing = get_db().google_calendar_tokens.find_one({"user_id": user_id})
    final_refresh = refresh_token or (existing.get("refresh_token") if existing else "")
    payload = {
        "user_id": user_id,
        "access_token": access_token,
        "refresh_token": final_refresh,
        "expires_at": now + timedelta(seconds=max(60, int(expires_in or 3600) - 60)),
        "google_email": google_email,
        "connected_at": existing.get("connected_at", now) if existing else now,
        "updated_at": now,
    }
    get_db().google_calendar_tokens.update_one(
        {"user_id": user_id}, {"$set": payload}, upsert=True
    )


def delete_google_token(user_id: str):
    get_db().google_calendar_tokens.delete_one({"user_id": user_id})


def log_calendar_sync(
    user_id: str,
    record_type: str,  # "booking" | "deadline"
    record_id: str,
    title: str,
    status: str,       # "synced" | "failed" | "removed"
    google_event_id: str | None = None,
    error_message: str = "",
):
    get_db().calendar_sync_logs.insert_one({
        "user_id": user_id,
        "record_type": record_type,
        "record_id": record_id,
        "title": title,
        "status": status,
        "google_event_id": google_event_id,
        "error_message": error_message,
        "created_at": utcnow(),
    })


def get_recent_sync_logs(user_id: str, days: int = 30, limit: int = 30) -> list[dict]:
    cutoff = utcnow() - timedelta(days=days)
    docs = list(
        get_db().calendar_sync_logs.find({
            "user_id": user_id,
            "created_at": {"$gte": cutoff},
        }).sort("created_at", -1).limit(limit)
    )
    for d in docs:
        d["_id_str"] = str(d["_id"])
    return docs


def get_deadline_exports_map(user_id: str) -> dict[str, dict]:
    """Map scholarship_id -> export record for this student."""
    rows = get_db().calendar_deadline_exports.find({"user_id": user_id})
    return {r["scholarship_id"]: r for r in rows}


def upsert_deadline_export(
    user_id: str,
    scholarship_id: str,
    scholarship_title: str,
    deadline_date: str,
    destination: str,
    reminder_preset: str,
    status: str,
    google_event_id: str | None = None,
    error_message: str = "",
):
    now = utcnow()
    updates = {
        "user_id": user_id,
        "scholarship_id": scholarship_id,
        "scholarship_title": scholarship_title,
        "deadline_date": deadline_date,
        "destination": destination,
        "reminder_preset": reminder_preset,
        "sync_status": status,
        "sync_error": error_message,
        "updated_at": now,
    }
    if google_event_id is not None:
        updates["google_event_id"] = google_event_id
    get_db().calendar_deadline_exports.update_one(
        {"user_id": user_id, "scholarship_id": scholarship_id},
        {"$set": updates, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )


def get_deadline_export_by_scholarship(user_id: str, scholarship_id: str) -> dict | None:
    return get_db().calendar_deadline_exports.find_one({
        "user_id": user_id,
        "scholarship_id": scholarship_id,
    })