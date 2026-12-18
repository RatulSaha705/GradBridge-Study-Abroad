from datetime import datetime, timedelta
from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity, utcnow
from . import mentor_booking_bp
from .mentor_booking_constants import (
    COUNTRIES,
    MENTOR_TOPICS,
    utc_to_bdt,
    bdt_to_utc,
)
from .mentor_slots_db import (
    list_verified_mentors_with_slot_summary,
    get_mentor_slots_in_range,
    get_open_slots_for_mentor,
)
from .mentor_bookings_db import (
    create_booking_atomic,
    reschedule_booking_atomic,
    cancel_booking,
    get_student_bookings,
    update_booking_calendar_sync,
)
from .calendar_sync_db import get_google_token
from .google_calendar_service import (
    sync_booking_event_for_user,
    delete_booking_event_for_user,
)


def _get_week_start_bdt(week_str: str | None) -> datetime:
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


@mentor_booking_bp.route("/mentors", methods=["GET", "POST"])
@role_required("student")
def find_mentors():
    user = get_current_user()
    student_id = str(user["_id"])

    if request.method == "POST":
        slot_id = request.form.get("slot_id", "").strip()
        topic = request.form.get("topic", "").strip() or "General mentoring"
        note = request.form.get("note", "").strip()
        add_to_calendar = request.form.get("add_to_calendar") == "on"
        mentor_id_back = request.form.get("mentor_id", "")
        week_back = request.form.get("week", "")

        booking, err = create_booking_atomic(slot_id, user, topic, note)
        if err:
            flash(err, "error")
            return redirect(
                url_for("mentor_booking.find_mentors", mentor_id=mentor_id_back, week=week_back, conflict="1")
            )

        log_activity("Booked mentor session", user["email"], f"{booking['mentor_name']} ({booking['date_label']})")

        # Optional Google Calendar sync for student (only if explicitly connected & checked)
        if add_to_calendar and get_google_token(student_id):
            ok, ev_id, sync_err = sync_booking_event_for_user(student_id, "student", booking)
            update_booking_calendar_sync(
                booking["_id_str"], "student", "synced" if ok else "failed", ev_id, sync_err
            )
            if not ok:
                flash("Session booked in GradBridge, but Google Calendar sync failed. You can retry from My sessions.", "warning")
            else:
                flash(f"Session booked with {booking['mentor_name']} and added to Google Calendar.", "success")
        else:
            flash(f"Session booked with {booking['mentor_name']} for {booking['date_label']}.", "success")

        # Also sync for mentor if mentor has connected Google Calendar
        if get_google_token(booking["mentor_id"]):
            m_ok, m_ev_id, m_err = sync_booking_event_for_user(booking["mentor_id"], "mentor", booking)
            update_booking_calendar_sync(
                booking["_id_str"], "mentor", "synced" if m_ok else "failed", m_ev_id, m_err
            )

        return redirect(url_for("mentor_booking.student_sessions"))

    q = request.args.get("q", "").strip()
    country = request.args.get("country", "").strip()
    topic = request.args.get("topic", "").strip()
    this_week = request.args.get("this_week") == "1"
    conflict = request.args.get("conflict") == "1"

    mentors = list_verified_mentors_with_slot_summary(
        q=q, country=country, topic=topic, has_slots_this_week=this_week
    )
    total_open_slots = sum(m["open_slots_count"] for m in mentors)

    selected_mentor_id = request.args.get("mentor_id", "").strip()
    selected_mentor = next((m for m in mentors if m["_id_str"] == selected_mentor_id), None)
    if not selected_mentor and mentors:
        selected_mentor = mentors[0]

    week_start_bdt = _get_week_start_bdt(request.args.get("week"))
    week_end_bdt = week_start_bdt + timedelta(days=7)
    prev_week = (week_start_bdt - timedelta(days=7)).strftime("%Y-%m-%d")
    next_week = (week_start_bdt + timedelta(days=7)).strftime("%Y-%m-%d")

    days_grid = []
    if selected_mentor:
        raw_slots = get_mentor_slots_in_range(
            selected_mentor["_id_str"],
            bdt_to_utc(week_start_bdt),
            bdt_to_utc(week_end_bdt),
            include_withdrawn=False,
        )
        by_date = {}
        for s in raw_slots:
            by_date.setdefault(s["date_iso"], []).append(s)

        # Show Mon–Fri by default; include Sat/Sun if mentor has weekend slots
        has_weekend = any(
            (week_start_bdt + timedelta(days=d)).strftime("%Y-%m-%d") in by_date for d in (5, 6)
        )
        num_days = 7 if has_weekend else 5
        for d in range(num_days):
            day_dt = week_start_bdt + timedelta(days=d)
            iso = day_dt.strftime("%Y-%m-%d")
            days_grid.append({
                "iso": iso,
                "header": day_dt.strftime("%a %d").upper(),
                "slots": by_date.get(iso, []),
            })

    google_connected = bool(get_google_token(student_id))

    return render_template(
        "mentor_find.html",
        user=user,
        mentors=mentors,
        total_open_slots=total_open_slots,
        selected_mentor=selected_mentor,
        days_grid=days_grid,
        week_start_iso=week_start_bdt.strftime("%Y-%m-%d"),
        week_label=f"{week_start_bdt.strftime('%d %b')}–{(week_start_bdt + timedelta(days=6)).strftime('%d %b %Y')}",
        prev_week=prev_week,
        next_week=next_week,
        countries=COUNTRIES,
        topics=MENTOR_TOPICS,
        filters={"q": q, "country": country, "topic": topic, "this_week": this_week},
        google_connected=google_connected,
        conflict=conflict,
    )


@mentor_booking_bp.route("/mentors/sessions", methods=["GET"])
@role_required("student")
def student_sessions():
    user = get_current_user()
    student_id = str(user["_id"])
    tab = request.args.get("tab", "upcoming")
    if tab not in ("upcoming", "past", "cancelled"):
        tab = "upcoming"

    grouped = get_student_bookings(student_id)
    reschedule_id = request.args.get("reschedule", "").strip()
    reschedule_booking = None
    reschedule_slots = []
    if reschedule_id:
        reschedule_booking = next(
            (b for b in grouped["upcoming"] if b["_id_str"] == reschedule_id), None
        )
        if reschedule_booking:
            reschedule_slots = get_open_slots_for_mentor(reschedule_booking["mentor_id"])

    return render_template(
        "student_sessions.html",
        user=user,
        tab=tab,
        grouped=grouped,
        sessions=grouped[tab],
        reschedule_booking=reschedule_booking,
        reschedule_slots=reschedule_slots,
        google_connected=bool(get_google_token(student_id)),
    )


@mentor_booking_bp.route("/mentors/sessions/<booking_id>/reschedule", methods=["POST"])
@role_required("student")
def reschedule_session(booking_id):
    user = get_current_user()
    student_id = str(user["_id"])
    new_slot_id = request.form.get("new_slot_id", "").strip()
    reason = request.form.get("reason", "").strip()

    updated, err = reschedule_booking_atomic(booking_id, student_id, new_slot_id, reason)
    if err:
        flash(err, "error")
        return redirect(url_for("mentor_booking.student_sessions", reschedule=booking_id))

    log_activity("Rescheduled mentor session", user["email"], f"{updated['mentor_name']} -> {updated['date_label']}")

    # Update existing Google Calendar event (PATCH, never duplicate)
    if get_google_token(student_id) and (
        updated.get("student_google_event_id") or updated.get("student_sync_status") == "failed"
    ):
        ok, ev_id, sync_err = sync_booking_event_for_user(student_id, "student", updated)
        update_booking_calendar_sync(
            updated["_id_str"], "student", "synced" if ok else "failed", ev_id, sync_err
        )
        if not ok:
            flash("Session rescheduled in GradBridge, but Google Calendar update failed. Click Retry sync.", "warning")
        else:
            flash(f"Session moved to {updated['date_label']} ({updated['time_range']}) and Google Calendar updated.", "success")
    else:
        flash(f"Session moved to {updated['date_label']} ({updated['time_range']}).", "success")

    if get_google_token(updated["mentor_id"]) and (
        updated.get("mentor_google_event_id") or updated.get("mentor_sync_status") == "failed"
    ):
        m_ok, m_ev_id, m_err = sync_booking_event_for_user(updated["mentor_id"], "mentor", updated)
        update_booking_calendar_sync(
            updated["_id_str"], "mentor", "synced" if m_ok else "failed", m_ev_id, m_err
        )

    return redirect(url_for("mentor_booking.student_sessions"))


@mentor_booking_bp.route("/mentors/sessions/<booking_id>/cancel", methods=["POST"])
@role_required("student")
def cancel_student_session(booking_id):
    user = get_current_user()
    student_id = str(user["_id"])
    reason = request.form.get("reason", "").strip()

    cancelled, err = cancel_booking(booking_id, "student", student_id, reason=reason, free_slot=True)
    if err:
        flash(err, "error")
        return redirect(url_for("mentor_booking.student_sessions"))

    log_activity("Cancelled mentor session", user["email"], f"{cancelled['mentor_name']} ({cancelled['date_label']})")

    if cancelled.get("student_google_event_id"):
        ok, sync_err = delete_booking_event_for_user(student_id, "student", cancelled)
        update_booking_calendar_sync(
            cancelled["_id_str"], "student", "removed" if ok else "failed", None, sync_err
        )

    if cancelled.get("mentor_google_event_id"):
        m_ok, m_err = delete_booking_event_for_user(cancelled["mentor_id"], "mentor", cancelled)
        update_booking_calendar_sync(
            cancelled["_id_str"], "mentor", "removed" if m_ok else "failed", None, m_err
        )

    flash("Session cancelled and the slot is now open for other students.", "success")
    return redirect(url_for("mentor_booking.student_sessions", tab="cancelled"))