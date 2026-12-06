"""CSRF protection and permission rules for the communities feature."""
import secrets
from flask import session, request, abort
from . import communities_bp


def csrf_token() -> str:
    if "community_csrf" not in session:
        session["community_csrf"] = secrets.token_hex(32)
    return session["community_csrf"]


@communities_bp.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("community_csrf", "")
        if not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
            abort(400, "Invalid or missing form token. Reload the page and try again.")


@communities_bp.context_processor
def inject_csrf():
    return {"csrf_token": csrf_token}


def is_verified_expert(user) -> bool:
    return bool(user and user.get("role") in ("professor", "mentor") and user.get("is_verified"))


def role_badge(user) -> str:
    """Badge is worked out from the current account, so it disappears if verification is removed."""
    if not user:
        return ""
    if user.get("role") == "admin":
        return "Admin"
    if is_verified_expert(user):
        return "Verified Professor" if user["role"] == "professor" else "Verified Mentor"
    return ""


def can_post(user, joined: bool) -> bool:
    """Only students who joined the community can start a thread."""
    return bool(user and user["role"] == "student" and joined)


def can_comment(user, joined: bool) -> bool:
    """Joined students can comment. Verified professors and mentors can answer anywhere."""
    return can_post(user, joined) or is_verified_expert(user)


def owns(user, doc) -> bool:
    return bool(user and doc and doc.get("author_id") == str(user["_id"]))
