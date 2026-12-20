import os

import requests

from ...db import get_db
from ...auth_utils import utcnow
from .notifications_db import mark_change_alerts_delivered


BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
BREVO_SENDER_EMAIL = os.getenv("BREVO_SENDER_EMAIL", "")
BREVO_SENDER_NAME = os.getenv("BREVO_SENDER_NAME", "GradBridge")

# Bounded daily digest: at most this many change alerts per email.
MAX_ALERTS_PER_DIGEST = 10


def send_daily_digest(to_email: str, recipient_name: str, alerts: list[dict]) -> bool:
    """Send a bounded daily deadline digest email via Brevo Transactional Email API.

    Returns True if the email was accepted for sending, False otherwise.
    Duplicate deliveries are prevented by the caller tracking which alerts were
    already included in a digest (delivered flag).
    """
    if not BREVO_API_KEY or not BREVO_SENDER_EMAIL:
        return False

    if not alerts:
        return True

    limited = alerts[:MAX_ALERTS_PER_DIGEST]
    rows = ""
    for alert in limited:
        old = alert.get("old_value") or "—"
        new = alert.get("new_value") or "—"
        rows += (
            "<tr>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{alert.get('scholarship_title','')}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{alert.get('field','')}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{old}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{new}</td>"
            "</tr>"
        )

    html_body = f"""<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:Arial,Helvetica,sans-serif;color:#1e293b;">
  <table width="100%" cellpadding="0" cellspacing="0" style="padding:32px 16px;">
    <tr>
      <td align="center">
        <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e2e8f0;">
          <tr>
            <td style="background:#1a5f58;padding:24px 32px;text-align:center;">
              <h1 style="margin:0;color:#ffffff;font-size:22px;letter-spacing:0.5px;">GradBridge</h1>
              <p style="margin:6px 0 0;color:#c7d2fe;font-size:12px;">Daily Scholarship Deadline Digest</p>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              <h2 style="margin:0 0 12px;font-size:20px;color:#0f172a;">Hi {recipient_name},</h2>
              <p style="margin:0 0 24px;font-size:14px;line-height:1.6;color:#475569;">
                Here are today's changes to scholarships you're tracking. Act early — deadlines approach quickly.
              </p>
              <table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
                <thead>
                  <tr style="background:#f8fafc;">
                    <th style="padding:10px;text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:0.8px;color:#64748b;">Scholarship</th>
                    <th style="padding:10px;text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:0.8px;color:#64748b;">Field</th>
                    <th style="padding:10px;text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:0.8px;color:#64748b;">Before</th>
                    <th style="padding:10px;text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:0.8px;color:#64748b;">Now</th>
                  </tr>
                </thead>
                <tbody>
                  {rows}
                </tbody>
              </table>
              <p style="margin:24px 0 0;font-size:13px;color:#64748b;">
                View your shortlist: <strong>gradbridge local dashboard</strong><br>
                You're receiving this because you opted in to deadline digests. Manage preferences in your profile settings.
              </p>
            </td>
          </tr>
          <tr>
            <td style="background:#f8fafc;padding:16px 32px;text-align:center;border-top:1px solid #e2e8f0;">
              <p style="margin:0;font-size:11px;color:#94a3b8;">GradBridge • USA • Canada • Australia • Germany</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    plain_text = (
        f"Hi {recipient_name},\n\n"
        f"Here are today's changes to scholarships you're tracking:\n\n"
    )
    for alert in limited:
        plain_text += (
            f"- {alert.get('scholarship_title','')}: {alert.get('field','')} changed "
            f"from '{alert.get('old_value') or '—'}' to '{alert.get('new_value') or '—'}'\n"
        )
    plain_text += "\nLog in to GradBridge to view your shortlist.\n\n— GradBridge Team"

    payload = {
        "sender": {"name": BREVO_SENDER_NAME, "email": BREVO_SENDER_EMAIL},
        "to": [{"email": to_email}],
        "subject": "Your GradBridge Scholarship Deadline Digest",
        "htmlContent": html_body,
        "textContent": plain_text,
    }

    try:
        resp = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "accept": "application/json",
                "api-key": BREVO_API_KEY,
                "content-type": "application/json",
            },
            json=payload,
            timeout=20,
        )
        return resp.status_code in (200, 201)
    except Exception:  # noqa: BLE001 - digest is best-effort
        return False


def send_digest_for_today() -> dict:
    """Send pending digests to every student who opted in.

    Picks up all undelivered change alerts for each student's shortlisted
    scholarships (not limited to today — a missed run is caught up on the
    next run). The `delivered` flag prevents re-sending, and a failed send
    leaves alerts undelivered so they are retried.

    Returns a summary dict with counts of students contacted and alerts delivered.
    Called by a scheduled task / admin action.
    """
    db = get_db()

    students = list(db.users.find({"role": "student", "is_active": True}))
    sent = 0
    total_alerts = 0

    for student in students:
        uid = str(student["_id"])
        prefs = db.notification_prefs.find_one({"user_id": uid})
        if not prefs or not prefs.get("email_digest"):
            continue

        # shortlisted scholarship ids
        shortlist_rows = list(
            db.scholarship_shortlists.find({"student_id": uid}, {"scholarship_id": 1})
        )
        shortlisted_ids = [row["scholarship_id"] for row in shortlist_rows]

        alerts = list(
            db.scholarship_change_alerts.find(
                {
                    "scholarship_id": {"$in": shortlisted_ids},
                    "delivered": {"$ne": True},
                }
            ).sort("created_at", -1)
        )
        if not alerts:
            continue

        name = student.get("name") or student.get("email") or "Student"
        ok = send_daily_digest(student["email"], name, alerts)
        if ok:
            sent += 1
            total_alerts += len(alerts)
            mark_change_alerts_delivered([str(a["_id"]) for a in alerts])
            db.notification_prefs.update_one(
                {"user_id": uid}, {"$set": {"last_digest_sent": utcnow()}}
            )

    return {"students_contacted": sent, "total_alerts_delivered": total_alerts}
