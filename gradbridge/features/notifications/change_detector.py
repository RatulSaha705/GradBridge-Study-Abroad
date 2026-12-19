"""Detect changes to scholarship fields when an admin saves an edit.

Records old/new value pairs so opted-in students receive change alerts and
daily digest emails. Only edits made inside GradBridge (admin catalog edits)
are detected — unobserved external website changes are intentionally out of
scope.
"""

from ...db import get_db
from ...auth_utils import get_current_user, utcnow
from .notifications_db import add_notification

# Fields whose changes trigger alerts, in display order.
TRACKED_FIELDS = [
    "title",
    "destination",
    "intake",
    "degree_level",
    "funding_coverage",
    "nationality_restrictions",
    "deadline",
    "deadline_timezone",
    "official_url",
    "last_verification_date",
    "notes",
]


def detect_and_record(scholarship_id: str, title: str, old_doc: dict, new_data: dict) -> int:
    """Compare old_doc against new_data for tracked fields.

    Records an old/new change alert for every field that differs, creates an
    in-app notification for each student who shortlisted the scholarship, and
    returns the number of alerts recorded.
    """
    actor = get_current_user()
    actor_email = actor["email"] if actor else ""
    actor_name = actor.get("name", "") if actor else ""

    recorded = 0
    changed_fields = []
    for field in TRACKED_FIELDS:
        old_value = old_doc.get(field)
        new_value = new_data.get(field)

        # Normalize both sides so empty string == "Unknown" == missing.
        old_normalized = _normalize(old_value)
        new_normalized = _normalize(new_value)

        if old_normalized == new_normalized:
            continue

        col = get_db().scholarship_change_alerts
        col.insert_one({
            "scholarship_id": scholarship_id,
            "scholarship_title": title,
            "field": field,
            "old_value": old_value,
            "new_value": new_value,
            "actor_email": actor_email,
            "actor_name": actor_name,
            "created_at": utcnow(),
            "delivered": False,
        })
        recorded += 1
        changed_fields.append(field)

    if recorded:
        _notify_shortlisted_students(scholarship_id, title, changed_fields, actor_name)

    return recorded


def _notify_shortlisted_students(scholarship_id: str, title: str, changed_fields: list, actor_name: str) -> None:
    """Create an in-app notification for every student who shortlisted this scholarship."""
    db = get_db()
    shortlist_rows = list(
        db.scholarship_shortlists.find({"scholarship_id": scholarship_id}, {"student_id": 1})
    )
    if not shortlist_rows:
        return

    fields_list = ", ".join(changed_fields)
    actor_line = f" by {actor_name}" if actor_name else ""

    for row in shortlist_rows:
        student_id = row["student_id"]
        add_notification(
            user_id=student_id,
            title="Scholarship updated",
            message=(
                f"'{title}' changed ({fields_list}){actor_line}. "
                "Open your shortlist to see the old and new values."
            ),
            link="/notifications/",
            category="alert",
        )


def _normalize(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text == "" or text == "Unknown":
        return ""
    return text
