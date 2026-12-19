from flask import Blueprint

notifications_bp = Blueprint(
    "notifications",
    __name__,
    url_prefix="/notifications",
    template_folder="frontend",
)

from . import notifications_routes  # noqa: E402, F401

__all__ = ["notifications_bp"]
