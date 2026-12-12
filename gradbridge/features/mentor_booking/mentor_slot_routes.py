from datetime import datetime, timedelta
from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity, utcnow
from . import mentor_booking_bp
from .mentor_booking_constants import (
    ALLOWED_DURATIONS,
    MENTOR_TOPICS,
    utc_to_bdt,
    bdt_to_utc,
    parse_bdt_slot_datetime,
)
from .mentor_slots_db import (
    create_mentor_slot,
    update_mentor_slot,
    withdraw_mentor_slot,
    get_mentor_slots_in_range,
    get_slot_by_id,
)
from .mentor_bookings_db import (
    get_mentor_bookings,
    cancel_booking,
    cancel_booking_by_slot_id,
    update_booking_calendar_sync,
)
from .google_calendar_service import delete_booking_event_for_user


def _week_start_bdt(week_str: str | None) -> datetime:
    now_bdt = utc_to_bdt(utcnow())
    today_monday = (now_bdt - timedelta(days=now_bdt.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    if week_str:
        try:
            parsed = datetime.strptime(week_str, "%Y-%m-%d")
            return parsed - timedelta(days=parsed.weekday())
        except ValueError:
            pass
    return today_monday


@mentor_booking_bp.route("/mentor/slots", methods=["GET", "POST"])
@role_required("mentor")
def mentor_slots():
    user = get_current_user()
    mentor_id = str(user["_id"])
    week_param = request.args.get("week") or request.form.get("week")
    week_start_bdt = _week_start_bdt(week_param)
    week_start_iso = week_start_bdt.strftime("%Y-%m-%d")
    form_error = None

    if request.method == "POST":
        if not user.get("is_verified"):
            flash("Only verified mentors can publish or manage session slots.", "warning")
            return redirect(url_for("mentor_booking.mentor_slots", week=week_start_iso))

        action = request.form.get("action", "save")
        slot_id = request.form.get("slot_id", "").strip()

        if action == "withdraw" and slot_id:
            withdrawn = withdraw_mentor_slot(slot_id, mentor_id)
            if not withdrawn:
                flash("Could not withdraw that slot.", "error")
            else:
                cancelled_b = cancel_booking_by_slot_id(
                    slot_id, reason="Mentor withdrew the slot"
                )
                if cancelled_b:
                    if cancelled_b.get("student_google_event_id"):
                        ok, err = delete_booking_event_for_user(
                            cancelled_b["student_id"], "student", cancelled_b
                        )
                        update_booking_calendar_sync(
                            cancelled_b["_id_str"], "student", "removed" if ok else "failed", None, err
                        )
                    if cancelled_b.get("mentor_google_event_id"):
                        m_ok, m_err = delete_booking_event_for_user(
                            mentor_id, "mentor", cancelled_b
                        )
                        update_booking_calendar_sync(
                            cancelled_b["_id_str"], "mentor", "removed" if m_ok else "failed", None, m_err
                        )
                    flash(
                        f"Slot withdrawn and {cancelled_b['student_name']}'s booking was cancelled.",
                        "warning",
                    )
                else:
                    flash("Slot withdrawn.", "success")
                log_activity("Withdrew mentor slot", user["email"], withdrawn["date_label"])
            return redirect(url_for("mentor_booking.mentor_slots", week=week_start_iso))

        # Create or update slot
        date_str = request.form.get("date", "").strip()
        time_str = request.form.get("start_time", "").strip()
        try:
            duration = int(request.form.get("duration_minutes", 45))
        except ValueError:
            duration = 45
        if duration not in ALLOWED_DURATIONS:
            duration = 45

        raw_topics = request.form.get("topics", "").strip()
        topics = [t.strip() for t in raw_topics.split(",") if t.strip()] or ["SOP & LOM strategy"]
        meeting_link = request.form.get("meeting_link", "").strip()
        repeat_4 = request.form.get("repeat_weekly") == "on"

        start_utc = parse_bdt_slot_datetime(date_str, time_str) if (date_str and time_str) else None

        if slot_id:
            updated, err = update_mentor_slot(
                slot_id, mentor_id, start_utc, duration, topics, meeting_link
            )
            if err:
                form_error = err
            else:
                log_activity("Updated mentor slot", user["email"], updated["date_label"])
                flash("Slot updated.", "success")
                return redirect(url_for("mentor_booking.mentor_slots", week=week_start_iso))
        else:
            if not start_utc:
                form_error = "Please enter a valid date and start time."
            else:
                weeks_to_create = 4 if repeat_4 else 1
                created_count = 0
                first_err = None
                for w in range(weeks_to_create):
                    occ_start = start_utc + timedelta(days=7 * w)
                    created, err = create_mentor_slot(user, occ_start, duration, topics, meeting_link)
                    if err:
                        if not first_err:
                            first_err = err
                    else:
                        created_count += 1
                if created_count == 0:
                    form_error = first_err or "Could not create slot."
                else:
                    log_activity("Created mentor slots", user["email"], f"{created_count} slot(s)")
                    msg = (
                        f"Created {created_count} weekly slots."
                        if weeks_to_create > 1
                        else "Session slot published."
                    )
                    if first_err and created_count < weeks_to_create:
                        msg += f" (Skipped overlapping week: {first_err})"
                    flash(msg, "success")
                    return redirect(url_for("mentor_booking.mentor_slots", week=week_start_iso))

    week_end_bdt = week_start_bdt + timedelta(days=7)
    slots = get_mentor_slots_in_range(
        mentor_id, bdt_to_utc(week_start_bdt), bdt_to_utc(week_end_bdt), include_withdrawn=True
    )

    by_date = {}
    for s in slots:
        by_date.setdefault(s["date_iso"], []).append(s)

    days_grid = []
    for d in range(7):
        day_dt = week_start_bdt + timedelta(days=d)
        iso = day_dt.strftime("%Y-%m-%d")
        days_grid.append({
            "iso": iso,
            "day_name": day_dt.strftime("%A"),
            "header": day_dt.strftime("%a %d").upper(),
            "slots": by_date.get(iso, []),
        })

    edit_slot_id = request.args.get("edit", "").strip()
    editing_slot = get_slot_by_id(edit_slot_id) if edit_slot_id else None
    if editing_slot and editing_slot["mentor_id"] != mentor_id:
        editing_slot = None

    prefill_date = request.args.get("date", "") or (
        editing_slot["date_iso"] if editing_slot else (utc_to_bdt(utcnow()) + timedelta(days=1)).strftime("%Y-%m-%d")
    )

    grouped_bookings = get_mentor_bookings(mentor_id)
    sync_failed_count = sum(
        1 for b in grouped_bookings["upcoming"] if b.get("mentor_sync_status") == "failed"
    )

    kpi = {
        "open": sum(1 for s in slots if s["status"] == "open"),
        "booked": sum(1 for s in slots if s["status"] == "booked"),
        "withdrawn": sum(1 for s in slots if s["status"] == "withdrawn"),
        "sync_failed": sync_failed_count,
    }

    return render_template(
        "mentor_slots.html",
        user=user,
        days_grid=days_grid,
        kpi=kpi,
        editing_slot=editing_slot,
        prefill_date=prefill_date,
        form_error=form_error,
        week_start_iso=week_start_iso,
        week_label=f"{week_start_bdt.strftime('%d %b')}–{(week_start_bdt + timedelta(days=6)).strftime('%d %b %Y')}",
        prev_week=(week_start_bdt - timedelta(days=7)).strftime("%Y-%m-%d"),
        next_week=(week_start_bdt + timedelta(days=7)).strftime("%Y-%m-%d"),
        durations=ALLOWED_DURATIONS,
        suggested_topics=MENTOR_TOPICS,
    )


@mentor_booking_bp.route("/mentor/bookings", methods=["GET"])
@role_required("mentor")
def mentor_bookings():
    user = get_current_user()
    mentor_id = str(user["_id"])
    tab = request.args.get("tab", "upcoming")
    if tab not in ("upcoming", "completed", "cancelled"):
        tab = "upcoming"

    grouped = get_mentor_bookings(mentor_id)
    return render_template(
        "mentor_bookings.html",
        user=user,
        tab=tab,
        grouped=grouped,
        bookings=grouped[tab],
    )


@mentor_booking_bp.route("/mentor/bookings/<booking_id>/cancel", methods=["POST"])
@role_required("mentor")
def cancel_mentor_booking(booking_id):
    user = get_current_user()
    mentor_id = str(user["_id"])
    reason = request.form.get("reason", "").strip() or "Cancelled by mentor"

    cancelled, err = cancel_booking(
        booking_id, "mentor", mentor_id, reason=reason, free_slot=False
    )
    if err:
        flash(err, "error")
        return redirect(url_for("mentor_booking.mentor_bookings"))

    # Per spec B4-P08: mentor cancel withdraws the slot and removes GradBridge calendar event
    withdraw_mentor_slot(cancelled["slot_id"], mentor_id)

    if cancelled.get("student_google_event_id"):
        ok, sync_err = delete_booking_event_for_user(cancelled["student_id"], "student", cancelled)
        update_booking_calendar_sync(
            cancelled["_id_str"], "student", "removed" if ok else "failed", None, sync_err
        )
    if cancelled.get("mentor_google_event_id"):
        m_ok, m_err = delete_booking_event_for_user(mentor_id, "mentor", cancelled)
        update_booking_calendar_sync(
            cancelled["_id_str"], "mentor", "removed" if m_ok else "failed", None, m_err
        )

    log_activity("Mentor cancelled booking", user["email"], f"{cancelled['student_name']} ({cancelled['date_label']})")
    flash("Booking cancelled, slot withdrawn, and GradBridge calendar event removed.", "warning")
    return redirect(url_for("mentor_booking.mentor_bookings", tab="cancelled"))