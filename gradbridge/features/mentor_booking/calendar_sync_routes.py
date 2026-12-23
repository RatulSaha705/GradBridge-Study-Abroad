import secrets
from flask import render_template, request, redirect, url_for, flash, session
from ...auth_utils import login_required, role_required, get_current_user, log_activity
from ..scholarships.scholarship_shortlist_db import get_shortlisted_scholarships
from ..scholarships.scholarship_catalog_db import get_scholarship_by_id
from . import mentor_booking_bp
from .mentor_booking_constants import REMINDER_PRESETS
from .mentor_bookings_db import get_booking_by_id, update_booking_calendar_sync
from .calendar_sync_db import (
    get_google_token,
    save_google_token,
    delete_google_token,
    get_recent_sync_logs,
    get_deadline_exports_map,
    upsert_deadline_export,
    get_deadline_export_by_scholarship,
)
from .google_calendar_service import (
    is_google_oauth_configured,
    build_oauth_authorize_url,
    exchange_code_for_tokens,
    revoke_token_best_effort,
    sync_booking_event_for_user,
    delete_booking_event_for_user,
    sync_deadline_event_for_student,
)


@mentor_booking_bp.route("/calendar", methods=["GET"])
@login_required
def calendar_sync_page():
    user = get_current_user()
    user_id = str(user["_id"])
    role = user.get("role", "student")

    token_doc = get_google_token(user_id)
    sync_logs = get_recent_sync_logs(user_id, days=30, limit=30)

    shortlisted = []
    exports_map = {}
    if role == "student":
        shortlisted = get_shortlisted_scholarships(user_id)
        exports_map = get_deadline_exports_map(user_id)

    return render_template(
        "calendar_sync.html",
        user=user,
        role=role,
        token_doc=token_doc,
        oauth_configured=is_google_oauth_configured(),
        sync_logs=sync_logs,
        shortlisted=shortlisted,
        exports_map=exports_map,
        reminder_presets=REMINDER_PRESETS,
    )


@mentor_booking_bp.route("/calendar/connect", methods=["GET"])
@login_required
def calendar_connect():
    if not is_google_oauth_configured():
        flash(
            "Google Calendar OAuth is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env.",
            "warning",
        )
        return redirect(url_for("mentor_booking.calendar_sync_page"))

    state = secrets.token_urlsafe(24)
    session["google_oauth_state"] = state
    return redirect(build_oauth_authorize_url(state))


@mentor_booking_bp.route("/calendar/callback", methods=["GET"])
@login_required
def calendar_callback():
    user = get_current_user()
    user_id = str(user["_id"])

    if request.args.get("error"):
        flash("Google Calendar authorization was cancelled. No events were created.", "info")
        return redirect(url_for("mentor_booking.calendar_sync_page"))

    expected_state = session.pop("google_oauth_state", None)
    returned_state = request.args.get("state")
    if not expected_state or expected_state != returned_state:
        flash("Invalid OAuth state. Please try connecting Google Calendar again.", "error")
        return redirect(url_for("mentor_booking.calendar_sync_page"))

    code = request.args.get("code", "")
    tokens, err = exchange_code_for_tokens(code)
    if err:
        flash(err, "error")
        return redirect(url_for("mentor_booking.calendar_sync_page"))

    save_google_token(
        user_id=user_id,
        access_token=tokens["access_token"],
        refresh_token=tokens.get("refresh_token"),
        expires_in=tokens.get("expires_in", 3600),
        google_email=tokens.get("email", ""),
    )
    log_activity("Connected Google Calendar", user["email"], tokens.get("email", ""))
    flash("Google Calendar connected. GradBridge will only create and update its own events.", "success")
    return redirect(url_for("mentor_booking.calendar_sync_page"))


@mentor_booking_bp.route("/calendar/disconnect", methods=["POST"])
@login_required
def calendar_disconnect():
    user = get_current_user()
    user_id = str(user["_id"])
    token_doc = get_google_token(user_id)
    revoke_token_best_effort(token_doc)
    delete_google_token(user_id)
    log_activity("Disconnected Google Calendar", user["email"], "")
    flash("Google Calendar disconnected. Your GradBridge bookings remain safe.", "info")
    return redirect(url_for("mentor_booking.calendar_sync_page"))


@mentor_booking_bp.route("/calendar/export-deadlines", methods=["POST"])
@role_required("student")
def export_deadlines():
    user = get_current_user()
    user_id = str(user["_id"])

    if not get_google_token(user_id):
        flash("Connect Google Calendar first before exporting deadlines.", "warning")
        return redirect(url_for("mentor_booking.calendar_sync_page"))

    selected_ids = request.form.getlist("scholarship_ids")
    reminder_preset = request.form.get("reminder_preset", "7d_1d")
    if reminder_preset not in REMINDER_PRESETS:
        reminder_preset = "7d_1d"

    if not selected_ids:
        flash("Select at least one shortlisted scholarship to export.", "warning")
        return redirect(url_for("mentor_booking.calendar_sync_page"))

    exports_map = get_deadline_exports_map(user_id)
    synced_count = 0
    failed_count = 0

    for sid in selected_ids:
        sch = get_scholarship_by_id(sid)
        if not sch:
            continue
        deadline_str = str(sch.get("deadline", "")).strip()
        if not deadline_str or deadline_str.lower() == "unknown":
            failed_count += 1
            upsert_deadline_export(
                user_id, sid, sch.get("title", "Scholarship"), "Unknown",
                sch.get("destination", ""), reminder_preset, "failed", None,
                "Deadline is Unknown and cannot be added to calendar.",
            )
            continue

        existing = exports_map.get(sid)
        existing_ev_id = existing.get("google_event_id") if existing else None
        ok, ev_id, err = sync_deadline_event_for_student(
            user_id=user_id,
            scholarship_id=sid,
            scholarship_title=sch.get("title", "Scholarship"),
            deadline_date=deadline_str,
            destination=sch.get("destination", ""),
            official_url=sch.get("official_url", ""),
            reminder_preset=reminder_preset,
            existing_event_id=existing_ev_id,
        )
        upsert_deadline_export(
            user_id, sid, sch.get("title", "Scholarship"), deadline_str,
            sch.get("destination", ""), reminder_preset,
            "synced" if ok else "failed", ev_id, err,
        )
        if ok:
            synced_count += 1
        else:
            failed_count += 1

    if synced_count and not failed_count:
        flash(f"Exported {synced_count} scholarship deadline(s) to Google Calendar.", "success")
    elif synced_count and failed_count:
        flash(f"Exported {synced_count} deadline(s), but {failed_count} failed. Check the sync log to retry.", "warning")
    else:
        flash("Could not export the selected deadlines. Check the sync log below and retry.", "error")

    return redirect(url_for("mentor_booking.calendar_sync_page"))


@mentor_booking_bp.route("/calendar/retry/<record_type>/<record_id>", methods=["POST"])
@login_required
def retry_calendar_sync(record_type, record_id):
    user = get_current_user()
    user_id = str(user["_id"])
    next_url = request.form.get("next") or url_for("mentor_booking.calendar_sync_page")

    if record_type == "booking":
        booking = get_booking_by_id(record_id)
        if not booking:
            flash("Booking not found.", "error")
            return redirect(next_url)

        if booking["student_id"] == user_id:
            side = "student"
        elif booking["mentor_id"] == user_id:
            side = "mentor"
        else:
            flash("You do not have permission to sync this booking.", "error")
            return redirect(next_url)

        if booking["status"] == "cancelled":
            ok, err = delete_booking_event_for_user(user_id, side, booking)
            update_booking_calendar_sync(booking["_id_str"], side, "removed" if ok else "failed", None, err)
        else:
            ok, ev_id, err = sync_booking_event_for_user(user_id, side, booking)
            update_booking_calendar_sync(booking["_id_str"], side, "synced" if ok else "failed", ev_id, err)

        if ok:
            flash("Google Calendar sync succeeded.", "success")
        else:
            flash(f"Retry failed: {err}", "error")
        return redirect(next_url)

    if record_type == "deadline":
        exp = get_deadline_export_by_scholarship(user_id, record_id)
        sch = get_scholarship_by_id(record_id)
        if not exp or not sch:
            flash("Deadline record not found.", "error")
            return redirect(next_url)

        ok, ev_id, err = sync_deadline_event_for_student(
            user_id=user_id,
            scholarship_id=record_id,
            scholarship_title=sch.get("title", exp.get("scholarship_title", "Scholarship")),
            deadline_date=str(sch.get("deadline", exp.get("deadline_date", ""))),
            destination=sch.get("destination", exp.get("destination", "")),
            official_url=sch.get("official_url", ""),
            reminder_preset=exp.get("reminder_preset", "7d_1d"),
            existing_event_id=exp.get("google_event_id"),
        )
        upsert_deadline_export(
            user_id, record_id, sch.get("title", ""), str(sch.get("deadline", "")),
            sch.get("destination", ""), exp.get("reminder_preset", "7d_1d"),
            "synced" if ok else "failed", ev_id, err,
        )
        if ok:
            flash("Deadline synced to Google Calendar.", "success")
        else:
            flash(f"Retry failed: {err}", "error")
        return redirect(next_url)

    flash("Unknown sync record type.", "error")
    return redirect(next_url)