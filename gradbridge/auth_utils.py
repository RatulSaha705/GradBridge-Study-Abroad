from datetime import datetime, timezone
from functools import wraps
from bson import ObjectId
from flask import session, redirect, url_for, flash
from .db import get_db


def utcnow():
    """Return naive UTC datetime compatible with PyMongo."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    try:
        user = get_db().users.find_one({"_id": ObjectId(user_id)})
    except Exception:
        return None
    if not user or not user.get("is_active", True):
        session.clear()
        return None
    return user


def log_activity(action: str, actor_email: str, target: str = ""):
    get_db().activity_logs.insert_one({
        "action": action,
        "actor_email": actor_email,
        "target": target,
        "created_at": utcnow(),
    })


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not get_current_user():
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if not user:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login"))
            if user.get("role") not in roles:
                flash("You do not have permission to view that page.", "error")
                return redirect(url_for("main.home"))
            return view(*args, **kwargs)
        return wrapped
    return decorator