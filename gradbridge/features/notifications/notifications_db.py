from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow


def get_notification_prefs(user_id: str) -> dict:
    """Return the user's notification preferences, filling in defaults."""
    doc = get_db().notification_prefs.find_one({"user_id": user_id})
    if not doc:
        return {
            "user_id": user_id,
            "email_digest": False,
            "change_alerts": True,
            "last_digest_sent": None,
        }
    return doc


def set_notification_prefs(user_id: str, email_digest: bool, change_alerts: bool) -> None:
    get_db().notification_prefs.update_one(
        {"user_id": user_id},
        {"$set": {
            "email_digest": email_digest,
            "change_alerts": change_alerts,
            "updated_at": utcnow(),
        }},
        upsert=True,
    )


def record_change_alert(
    scholarship_id: str,
    title: str,
    field: str,
    old_value,
    new_value,
    actor_email: str,
    actor_name: str = "",
) -> str:
    """Record an old/new value change for a saved scholarship. Returns inserted id."""
    doc = {
        "scholarship_id": scholarship_id,
        "scholarship_title": title,
        "field": field,
        "old_value": old_value,
        "new_value": new_value,
        "actor_email": actor_email,
        "actor_name": actor_name,
        "created_at": utcnow(),
    }
    return str(get_db().scholarship_change_alerts.insert_one(doc).inserted_id)


def get_unnotified_change_alerts(student_id: str, shortlisted_ids) -> list[dict]:
    """Return change alerts for scholarships the student has shortlisted,
    that have not yet been delivered in a digest."""
    if not shortlisted_ids:
        return []
    alerts = list(
        get_db().scholarship_change_alerts.find(
            {
                "scholarship_id": {"$in": shortlisted_ids},
                "delivered": {"$ne": True},
            }
        ).sort("created_at", -1)
    )
    return alerts


def mark_change_alerts_delivered(alert_ids) -> None:
    if not alert_ids:
        return
    get_db().scholarship_change_alerts.update_many(
        {"_id": {"$in": [ObjectId(aid) for aid in alert_ids if ObjectId.is_valid(aid)]}},
        {"$set": {"delivered": True}},
    )


def add_notification(user_id: str, title: str, message: str, link: str = "", category: str = "alert") -> str:
    """Create an in-app notification for a user."""
    doc = {
        "user_id": user_id,
        "title": title,
        "message": message,
        "link": link,
        "category": category,
        "read": False,
        "dismissed": False,
        "created_at": utcnow(),
    }
    return str(get_db().notifications.insert_one(doc).inserted_id)


def get_notifications(user_id: str, unread_only: bool = False) -> list[dict]:
    query = {"user_id": user_id, "dismissed": False}
    if unread_only:
        query["read"] = False
    return list(get_db().notifications.find(query).sort("created_at", -1))


def mark_notifications_read(user_id: str, notification_ids) -> None:
    if not notification_ids:
        return
    get_db().notifications.update_many(
        {"_id": {"$in": [ObjectId(nid) for nid in notification_ids if ObjectId.is_valid(nid)]}},
        {"$set": {"read": True}},
    )


def dismiss_notification(user_id: str, notification_id: str) -> None:
    try:
        oid = ObjectId(notification_id)
    except Exception:
        return
    get_db().notifications.update_one(
        {"_id": oid}, {"$set": {"dismissed": True}}
    )


def get_unread_notification_count(user_id: str) -> int:
    return get_db().notifications.count_documents(
        {"user_id": user_id, "read": False, "dismissed": False}
    )
