import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from flask import current_app


def send_otp_email(to_email: str, otp_code: str, purpose: str, recipient_name: str = "User"):
    smtp_email = (current_app.config.get("SMTP_EMAIL") or "").strip()
    # Gmail shows App Passwords grouped with spaces (e.g. "abcd efgh ijkl mnop");
    # smtplib sends them verbatim and Gmail drops the connection. Strip spaces.
    smtp_password = (current_app.config.get("SMTP_APP_PASSWORD") or "").replace(" ", "").strip()

    if not smtp_email or not smtp_password:
        raise RuntimeError("SMTP_EMAIL and SMTP_APP_PASSWORD must be configured.")

    if purpose == "admin_login":
        subject = "GradBridge Admin Login Verification Code"
        heading = "Admin Login Verification"
        intro = "A login attempt was made for your GradBridge Admin account. Enter the code below to complete sign-in."
        badge_text = "ADMIN 2FA SECURITY"
        badge_color = "#dc2626"
    else:
        subject = "Verify Your Email — GradBridge Registration"
        heading = "Confirm Your GradBridge Account"
        intro = "Welcome to GradBridge! Use the verification code below to finish creating your account."
        badge_text = "EMAIL VERIFICATION"
        badge_color = "#4f46e5"

    plain_text = (
        f"Hi {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Your 6-digit verification code is: {otp_code}\n\n"
        f"This code expires in 10 minutes. If you did not request this, you can safely ignore this email.\n\n"
        f"— GradBridge Team"
    )

    html_body = f"""<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:Arial,Helvetica,sans-serif;color:#1e293b;">
  <table width="100%" cellpadding="0" cellspacing="0" style="padding:32px 16px;">
    <tr>
      <td align="center">
        <table width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e2e8f0;">
          <tr>
            <td style="background:#312e81;padding:24px 32px;text-align:center;">
              <h1 style="margin:0;color:#ffffff;font-size:22px;letter-spacing:0.5px;">GradBridge</h1>
              <p style="margin:6px 0 0;color:#c7d2fe;font-size:12px;">Postgraduate Scholarship &amp; Mentorship Platform</p>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              <span style="display:inline-block;background:{badge_color};color:#ffffff;font-size:11px;font-weight:bold;padding:4px 10px;border-radius:999px;letter-spacing:0.8px;">{badge_text}</span>
              <h2 style="margin:16px 0 8px;font-size:20px;color:#0f172a;">{heading}</h2>
              <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#475569;">
                Hi <strong>{recipient_name}</strong>,<br>{intro}
              </p>
              <div style="background:#f8fafc;border:2px dashed #cbd5e1;border-radius:10px;padding:20px;text-align:center;margin:24px 0;">
                <p style="margin:0 0 6px;font-size:12px;color:#64748b;text-transform:uppercase;letter-spacing:1px;">Your Verification Code</p>
                <p style="margin:0;font-size:34px;font-weight:bold;letter-spacing:8px;color:#1e1b4b;font-family:'Courier New',monospace;">{otp_code}</p>
              </div>
              <p style="margin:0;font-size:13px;color:#64748b;line-height:1.5;">
                This code expires in <strong>10 minutes</strong>. Never share this code with anyone.
                If you didn't request this, you can safely ignore this email.
              </p>
            </td>
          </tr>
          <tr>
            <td style="background:#f8fafc;padding:16px 32px;text-align:center;border-top:1px solid #e2e8f0;">
              <p style="margin:0;font-size:12px;color:#94a3b8;">GradBridge • USA • Canada • Australia • Germany</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"GradBridge <{smtp_email}>"
    msg["To"] = to_email
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    payload = msg.as_string()

    # Try implicit TLS on 465 first, then STARTTLS on 587. "Connection
    # unexpectedly closed" on 465 often means the network/ISP or antivirus
    # intercepts port 465, or Gmail hung up mid-handshake; 587 via STARTTLS
    # frequently succeeds where 465 does not.
    attempts = []
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(smtp_email, smtp_password)
            server.sendmail(smtp_email, to_email, payload)
        return
    except Exception as exc:  # noqa: BLE001 - fall through to next attempt
        attempts.append(f"port 465: {exc}")

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_email, smtp_password)
            server.sendmail(smtp_email, to_email, payload)
        return
    except Exception as exc:  # noqa: BLE001
        attempts.append(f"port 587: {exc}")

    raise RuntimeError(
        "Could not reach Gmail SMTP. Check that SMTP_EMAIL is your Gmail address "
        "and SMTP_APP_PASSWORD is a 16-character Gmail App Password (not your "
        "account password), and that ports 465/587 are not blocked. Details: "
        + "; ".join(attempts)
    )