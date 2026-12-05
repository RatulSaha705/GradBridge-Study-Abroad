from functools import wraps
from flask import jsonify
from ...auth_utils import get_current_user


def api_role_required(*roles):
    """Like role_required, but answers with JSON (401/403) instead of redirects,
    so Postman always receives a readable status code."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"error": "Authentication required. Log in first."}), 401
            if user.get("role") not in roles:
                return jsonify({"error": "Your role is not allowed to use this endpoint."}), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator
