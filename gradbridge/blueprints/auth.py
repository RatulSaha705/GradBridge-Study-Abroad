import secrets
from datetime import timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from ..db import get_db
from ..mailer import send_otp_email
from ..auth_utils import utcnow, log_activity, get_current_user
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

ALLOWED_PUBLIC_ROLES = {"student", "professor", "mentor"}
OTP_EXPIRY_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60
def _go(endpoint, **values):
    """Redirect for normal requests; JSON for the bow-and-arrow animation (X-Bow header)."""
    target = url_for(endpoint, **values)
    if request.headers.get("X-Bow") == "1":
        return jsonify(ok=True, redirect=target)
    return redirect(target)

def _create_and_send_otp(email: str, purpose: str, recipient_name: str, payload: dict | None = None):
    db = get_db()
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    now = utcnow()

    db.otp_codes.delete_many({"email": email, "purpose": purpose})
    db.otp_codes.insert_one({
        "email": email,
        "purpose": purpose,
        "otp_hash": generate_password_hash(otp_code),
        "payload": payload or {},
        "attempts": 0,
        "created_at": now,
        "expires_at": now + timedelta(minutes=OTP_EXPIRY_MINUTES),
    })

    send_otp_email(email, otp_code, purpose, recipient_name)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user():
        return redirect(url_for("dashboard.home"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        role = request.form.get("role", "student").strip().lower()

        if not name or not email or not password:
            flash("Name, email, and password are required.", "error")
            return render_template("auth/register.html")

        if role not in ALLOWED_PUBLIC_ROLES:
            flash("Invalid role selected.", "error")
            return render_template("auth/register.html")

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "error")
            return render_template("auth/register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("auth/register.html")

        db = get_db()
        if db.users.find_one({"email": email}):
            flash("An account with this email already exists. Please log in.", "error")
            return redirect(url_for("auth.login"))

        # Build role-specific initial profile
        if role == "student":
            profile = {
                "degree_level": request.form.get("degree_level", "").strip(),
                "cgpa": request.form.get("cgpa", "").strip(),
                "completed_courses": [],
                "research_interests": [x.strip() for x in request.form.get("research_interests", "").split(",") if x.strip()],
                "skills": [],
                "ielts_score": "",
                "ielts_valid_until": "",
                "gre_score": "",
                "gre_valid_until": "",
            }
        elif role == "professor":
            profile = {
                "institution": request.form.get("institution", "").strip(),
                "research_areas": [x.strip() for x in request.form.get("research_area", "").split(",") if x.strip()],
                "publications": [],
                "funding_availability": "Unknown",
            }
        else:  # mentor
            profile = {
                "university": request.form.get("university", "").strip(),
                "graduation_year": request.form.get("graduation_year", "").strip(),
                "study_abroad_background": "",
                "expertise": [],
            }

        payload = {
            "name": name,
            "email": email,
            "password_hash": generate_password_hash(password),
            "role": role,
            "profile": profile,
        }

        try:
            _create_and_send_otp(email, "register", name, payload)
        except Exception as exc:
            flash(f"Could not send verification email: {exc}", "error")
            return render_template("auth/register.html")

        session["pending_register_email"] = email
        flash(f"We sent a 6-digit verification code to {email}.", "success")
        return _go("auth.verify_register_otp")
        

    return render_template("auth/register.html")


@auth_bp.route("/verify-register-otp", methods=["GET", "POST"])
def verify_register_otp():
    email = session.get("pending_register_email")
    if not email:
        flash("Please complete the registration form first.", "warning")
        return redirect(url_for("auth.register"))

    if request.method == "POST":
        otp_input = request.form.get("otp", "").strip()
        db = get_db()
        record = db.otp_codes.find_one({"email": email, "purpose": "register"})

        if not record:
            flash("No active verification code found. Please register again.", "error")
            return redirect(url_for("auth.register"))

        if utcnow() > record["expires_at"]:
            db.otp_codes.delete_one({"_id": record["_id"]})
            flash("Verification code expired. Please request a new one.", "error")
            return redirect(url_for("auth.register"))

        if record["attempts"] >= OTP_MAX_ATTEMPTS:
            db.otp_codes.delete_one({"_id": record["_id"]})
            flash("Too many incorrect attempts. Please register again.", "error")
            return redirect(url_for("auth.register"))

        if not check_password_hash(record["otp_hash"], otp_input):
            db.otp_codes.update_one({"_id": record["_id"]}, {"$inc": {"attempts": 1}})
            remaining = OTP_MAX_ATTEMPTS - (record["attempts"] + 1)
            flash(f"Invalid code. {remaining} attempt(s) remaining.", "error")
            return render_template("auth/verify_otp.html", email=email, mode="register")

        # OTP verified -> create user account
        p = record["payload"]
        if db.users.find_one({"email": p["email"]}):
            db.otp_codes.delete_one({"_id": record["_id"]})
            flash("Account already exists. Please log in.", "warning")
            return redirect(url_for("auth.login"))

        now = utcnow()
        user_doc = {
            "name": p["name"],
            "email": p["email"],
            "password_hash": p["password_hash"],
            "role": p["role"],
            "is_verified": p["role"] == "student",  # Professors & mentors require Admin approval
            "is_active": True,
            "email_verified": True,
            "profile": p["profile"],
            "created_at": now,
            "updated_at": now,
        }
        result = db.users.insert_one(user_doc)
        db.otp_codes.delete_one({"_id": record["_id"]})
        session.pop("pending_register_email", None)

        session["user_id"] = str(result.inserted_id)
        session["role"] = p["role"]
        log_activity("user_registered", p["email"], f"role={p['role']}")

        flash("Email verified! Your GradBridge account is ready.", "success")
        return _go("dashboard.home")

    return render_template("auth/verify_otp.html", email=email, mode="register")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user():
        return redirect(url_for("dashboard.home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()
        user = db.users.find_one({"email": email})

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html")

        if not user.get("is_active", True):
            flash("Your account has been deactivated. Contact an administrator.", "error")
            return render_template("auth/login.html")

        # Admin MUST verify OTP on every login
        if user["role"] == "admin":
            try:
                _create_and_send_otp(email, "admin_login", user["name"])
            except Exception as exc:
                flash(f"Could not send admin OTP email: {exc}", "error")
                return render_template("auth/login.html")

            session["pending_admin_email"] = email
            flash("Admin login requires OTP verification. Check your email for the 6-digit code.", "success")
            return _go("auth.verify_admin_otp")

        # Normal users log in directly with password (no OTP needed)
        session["user_id"] = str(user["_id"])
        session["role"] = user["role"]
        log_activity("user_login", email, f"role={user['role']}")
        flash(f"Welcome back, {user['name']}!", "success")
        return _go("dashboard.home")

    return render_template("auth/login.html")


@auth_bp.route("/verify-admin-otp", methods=["GET", "POST"])
def verify_admin_otp():
    email = session.get("pending_admin_email")
    if not email:
        flash("Please sign in with your admin credentials first.", "warning")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        otp_input = request.form.get("otp", "").strip()
        db = get_db()
        record = db.otp_codes.find_one({"email": email, "purpose": "admin_login"})

        if not record or utcnow() > record["expires_at"]:
            flash("Verification code expired. Please log in again.", "error")
            session.pop("pending_admin_email", None)
            return redirect(url_for("auth.login"))

        if record["attempts"] >= OTP_MAX_ATTEMPTS:
            db.otp_codes.delete_one({"_id": record["_id"]})
            session.pop("pending_admin_email", None)
            flash("Too many incorrect attempts. Please log in again.", "error")
            return redirect(url_for("auth.login"))

        if not check_password_hash(record["otp_hash"], otp_input):
            db.otp_codes.update_one({"_id": record["_id"]}, {"$inc": {"attempts": 1}})
            remaining = OTP_MAX_ATTEMPTS - (record["attempts"] + 1)
            flash(f"Invalid code. {remaining} attempt(s) remaining.", "error")
            return render_template("auth/verify_otp.html", email=email, mode="admin_login")

        user = db.users.find_one({"email": email, "role": "admin", "is_active": True})
        db.otp_codes.delete_one({"_id": record["_id"]})
        session.pop("pending_admin_email", None)

        if not user:
            flash("Admin account not found or inactive.", "error")
            return redirect(url_for("auth.login"))

        session["user_id"] = str(user["_id"])
        session["role"] = "admin"
        log_activity("admin_login_otp_verified", email)
        flash("Admin verification successful!", "success")
        return _go("dashboard.home")

    return render_template("auth/verify_otp.html", email=email, mode="admin_login")


@auth_bp.route("/resend-otp/<mode>", methods=["POST"])
def resend_otp(mode):
    if mode == "register":
        email = session.get("pending_register_email")
        redirect_target = "auth.verify_register_otp"
    elif mode == "admin_login":
        email = session.get("pending_admin_email")
        redirect_target = "auth.verify_admin_otp"
    else:
        return redirect(url_for("auth.login"))

    if not email:
        flash("Session expired. Please start again.", "warning")
        return redirect(url_for("auth.login"))

    db = get_db()
    existing = db.otp_codes.find_one({"email": email, "purpose": mode})
    if existing and (utcnow() - existing["created_at"]).total_seconds() < RESEND_COOLDOWN_SECONDS:
        flash("Please wait 60 seconds before requesting a new code.", "warning")
        return redirect(url_for(redirect_target))

    payload = existing.get("payload", {}) if existing else {}
    name = payload.get("name", "User")
    if mode == "admin_login":
        admin = db.users.find_one({"email": email})
        name = admin["name"] if admin else "Admin"

    try:
        _create_and_send_otp(email, mode, name, payload)
        flash(f"A fresh 6-digit code has been sent to {email}.", "success")
    except Exception as exc:
        flash(f"Could not resend email: {exc}", "error")

    return redirect(url_for(redirect_target))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    user = get_current_user()
    if user:
        log_activity("user_logout", user["email"])
    session.clear()
    flash("You have been logged out.", "success")
    return _go("auth.login")