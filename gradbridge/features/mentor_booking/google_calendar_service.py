"""
Google Calendar REST API v3 & OAuth2 service using `requests` (zero extra SDKs).
Strictly creates, updates, and deletes ONLY GradBridge-created events by their retained IDs.
MongoDB remains the authoritative booking store; external edits in Google never alter MongoDB.
"""

from datetime import datetime, timedelta
from urllib.parse import urlencode
import requests
from flask import current_app
from ...auth_utils import utcnow
from .mentor_booking_constants import BDT_TZ_NAME, REMINDER_PRESETS
from .calendar_sync_db import (
    get_google_token,
    save_google_token,
    log_calendar_sync,
)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"

# Narrow calendar.events scope + email to display masked connected account
OAUTH_SCOPES = "https://www.googleapis.com/auth/calendar.events openid email"


def is_google_oauth_configured() -> bool:
    return bool(
        current_app.config.get("GOOGLE_CLIENT_ID")
        and current_app.config.get("GOOGLE_CLIENT_SECRET")
    )


def build_oauth_authorize_url(state: str) -> str:
    params = {
        "client_id": current_app.config["GOOGLE_CLIENT_ID"],
        "redirect_uri": current_app.config["GOOGLE_REDIRECT_URI"],
        "response_type": "code",
        "scope": OAUTH_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_code_for_tokens(code: str) -> tuple[dict | None, str | None]:
    try:
        resp = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": current_app.config["GOOGLE_CLIENT_ID"],
                "client_secret": current_app.config["GOOGLE_CLIENT_SECRET"],
                "redirect_uri": current_app.config["GOOGLE_REDIRECT_URI"],
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        if not resp.ok:
            return None, f"Google token exchange failed ({resp.status_code})."
        data = resp.json()
        access_token = data.get("access_token")
        if not access_token:
            return None, "Google did not return an access token."

        # Fetch connected account email
        email = ""
        try:
            u_resp = requests.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=8,
            )
            if u_resp.ok:
                email = u_resp.json().get("email", "")
        except Exception:
            pass

        return {
            "access_token": access_token,
            "refresh_token": data.get("refresh_token"),
            "expires_in": data.get("expires_in", 3600),
            "email": email,
        }, None
    except requests.Timeout:
        return None, "Google didn't respond (timeout)."
    except Exception as exc:
        return None, f"OAuth error: {exc}"


def revoke_token_best_effort(token_doc: dict | None):
    if not token_doc:
        return
    token = token_doc.get("refresh_token") or token_doc.get("access_token")
    if not token:
        return
    try:
        requests.post(GOOGLE_REVOKE_URL, params={"token": token}, timeout=6)
    except Exception:
        pass


def _get_valid_access_token(user_id: str) -> tuple[str | None, str | None]:
    token_doc = get_google_token(user_id)
    if not token_doc:
        return None, "Google Calendar is not connected."

    if token_doc.get("expires_at") and token_doc["expires_at"] > utcnow():
        return token_doc["access_token"], None

    refresh_token = token_doc.get("refresh_token")
    if not refresh_token:
        return None, "Google session expired. Please reconnect Google Calendar."

    if not is_google_oauth_configured():
        return None, "Google Calendar credentials are not configured on the server."

    try:
        resp = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": current_app.config["GOOGLE_CLIENT_ID"],
                "client_secret": current_app.config["GOOGLE_CLIENT_SECRET"],
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=10,
        )
        if not resp.ok:
            return None, f"Token refresh failed ({resp.status_code}). Please reconnect."
        data = resp.json()
        new_access = data.get("access_token")
        if not new_access:
            return None, "Token refresh returned no access token."
        save_google_token(
            user_id=user_id,
            access_token=new_access,
            refresh_token=refresh_token,
            expires_in=data.get("expires_in", 3600),
            google_email=token_doc.get("google_email", ""),
        )
        return new_access, None
    except requests.Timeout:
        return None, "Google didn't respond (timeout)."
    except Exception as exc:
        return None, f"Could not refresh Google token: {exc}"


def _to_rfc3339_utc(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sync_booking_event_for_user(
    user_id: str,
    side: str,  # "student" or "mentor"
    booking: dict,
) -> tuple[bool, str | None, str]:
    """
    Create or update (PATCH) ONLY the GradBridge-owned Google Calendar event for a booking.
    Returns (success, google_event_id, error_message).
    """
    access_token, err = _get_valid_access_token(user_id)
    title_for_log = f"Session · {booking['mentor_name']}, {booking['date_label']}"
    if err:
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", None, err)
        return False, None, err

    existing_event_id = (
        booking.get("student_google_event_id")
        if side == "student"
        else booking.get("mentor_google_event_id")
    )

    counterpart = booking["mentor_name"] if side == "student" else booking["student_name"]
    description_lines = [
        f"GradBridge Volunteer Mentoring Session ({booking['duration_minutes']} min)",
        f"Topic: {booking['topic']}",
        f"With: {counterpart}",
    ]
    if booking.get("meeting_link"):
        description_lines.append(f"Meeting link: {booking['meeting_link']}")
    if booking.get("note"):
        description_lines.append(f"Student note: {booking['note']}")
    description_lines.append(
        "\nManaged by GradBridge. Edits made in Google Calendar do not change your GradBridge booking."
    )

    body = {
        "summary": f"GradBridge Mentoring: {booking['topic']} ({counterpart})",
        "description": "\n".join(description_lines),
        "start": {"dateTime": _to_rfc3339_utc(booking["start_utc"]), "timeZone": BDT_TZ_NAME},
        "end": {"dateTime": _to_rfc3339_utc(booking["end_utc"]), "timeZone": BDT_TZ_NAME},
        "extendedProperties": {
            "private": {
                "gradbridge_managed": "true",
                "gradbridge_record_type": "booking",
                "gradbridge_record_id": booking["_id_str"],
            }
        },
    }
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    try:
        if existing_event_id:
            resp = requests.patch(
                f"{GOOGLE_CALENDAR_EVENTS_URL}/{existing_event_id}",
                headers=headers,
                json=body,
                timeout=10,
            )
            # If user manually deleted the event in Google Calendar, re-create cleanly
            if resp.status_code in (404, 410):
                resp = requests.post(GOOGLE_CALENDAR_EVENTS_URL, headers=headers, json=body, timeout=10)
        else:
            resp = requests.post(GOOGLE_CALENDAR_EVENTS_URL, headers=headers, json=body, timeout=10)

        if not resp.ok:
            msg = f"Google Calendar API error ({resp.status_code})."
            log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", existing_event_id, msg)
            return False, existing_event_id, msg

        event_id = resp.json().get("id") or existing_event_id
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "synced", event_id, "")
        return True, event_id, ""
    except requests.Timeout:
        msg = "Google didn't respond (timeout)."
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", existing_event_id, msg)
        return False, existing_event_id, msg
    except Exception as exc:
        msg = f"Calendar sync failed: {exc}"
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", existing_event_id, msg)
        return False, existing_event_id, msg


def delete_booking_event_for_user(
    user_id: str,
    side: str,
    booking: dict,
) -> tuple[bool, str]:
    """Delete ONLY the retained GradBridge Google Calendar event ID when a booking is cancelled."""
    event_id = (
        booking.get("student_google_event_id")
        if side == "student"
        else booking.get("mentor_google_event_id")
    )
    if not event_id:
        return True, ""

    access_token, err = _get_valid_access_token(user_id)
    title_for_log = f"Session · {booking['mentor_name']}, {booking['date_label']}"
    if err:
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", event_id, err)
        return False, err

    try:
        resp = requests.delete(
            f"{GOOGLE_CALENDAR_EVENTS_URL}/{event_id}",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        if resp.status_code in (200, 204, 404, 410):
            log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "removed", event_id, "")
            return True, ""
        msg = f"Could not remove Google event ({resp.status_code})."
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", event_id, msg)
        return False, msg
    except requests.Timeout:
        msg = "Google didn't respond (timeout)."
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", event_id, msg)
        return False, msg
    except Exception as exc:
        msg = f"Calendar delete failed: {exc}"
        log_calendar_sync(user_id, "booking", booking["_id_str"], title_for_log, "failed", event_id, msg)
        return False, msg


def sync_deadline_event_for_student(
    user_id: str,
    scholarship_id: str,
    scholarship_title: str,
    deadline_date: str,  # YYYY-MM-DD
    destination: str,
    official_url: str,
    reminder_preset: str = "7d_1d",
    existing_event_id: str | None = None,
) -> tuple[bool, str | None, str]:
    """Create or update an all-day Google Calendar deadline event for a saved scholarship."""
    access_token, err = _get_valid_access_token(user_id)
    title_for_log = f"Deadline · {scholarship_title}, {deadline_date}"
    if err:
        log_calendar_sync(user_id, "deadline", scholarship_id, title_for_log, "failed", existing_event_id, err)
        return False, existing_event_id, err

    try:
        start_dt = datetime.strptime(deadline_date[:10], "%Y-%m-%d")
    except ValueError:
        msg = "Scholarship deadline date is unknown or invalid."
        log_calendar_sync(user_id, "deadline", scholarship_id, title_for_log, "failed", existing_event_id, msg)
        return False, existing_event_id, msg

    end_date_str = (start_dt + timedelta(days=1)).strftime("%Y-%m-%d")
    preset = REMINDER_PRESETS.get(reminder_preset, REMINDER_PRESETS["7d_1d"])
    reminders_obj = (
        {"useDefault": False, "overrides": preset["overrides"]}
        if preset["overrides"]
        else {"useDefault": False, "overrides": []}
    )

    body = {
        "summary": f"Deadline: {scholarship_title} ({destination})",
        "description": (
            f"GradBridge Saved Scholarship Deadline\n"
            f"Destination: {destination}\n"
            f"Official source: {official_url or 'See GradBridge catalog'}\n\n"
            f"Managed by GradBridge."
        ),
        "start": {"date": deadline_date[:10]},
        "end": {"date": end_date_str},
        "reminders": reminders_obj,
        "extendedProperties": {
            "private": {
                "gradbridge_managed": "true",
                "gradbridge_record_type": "deadline",
                "gradbridge_record_id": scholarship_id,
            }
        },
    }
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    try:
        if existing_event_id:
            resp = requests.patch(
                f"{GOOGLE_CALENDAR_EVENTS_URL}/{existing_event_id}",
                headers=headers,
                json=body,
                timeout=10,
            )
            if resp.status_code in (404, 410):
                resp = requests.post(GOOGLE_CALENDAR_EVENTS_URL, headers=headers, json=body, timeout=10)
        else:
            resp = requests.post(GOOGLE_CALENDAR_EVENTS_URL, headers=headers, json=body, timeout=10)

        if not resp.ok:
            msg = f"Google Calendar API error ({resp.status_code})."
            log_calendar_sync(user_id, "deadline", scholarship_id, title_for_log, "failed", existing_event_id, msg)
            return False, existing_event_id, msg

        event_id = resp.json().get("id") or existing_event_id
        log_calendar_sync(user_id, "deadline", scholarship_id, title_for_log, "synced", event_id, "")
        return True, event_id, ""
    except requests.Timeout:
        msg = "Google didn't respond (timeout)."
        log_calendar_sync(user_id, "deadline", scholarship_id, title_for_log, "failed", existing_event_id, msg)
        return False, existing_event_id, msg
    except Exception as exc:
        msg = f"Deadline export failed: {exc}"
        log_calendar_sync(user_id, "deadline", scholarship_id, title_for_log, "failed", existing_event_id, msg)
        return False, existing_event_id, msg