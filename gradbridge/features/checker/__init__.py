from flask import Blueprint

checker_bp = Blueprint(
    "checker",
    __name__,
    url_prefix="/checker",
    template_folder="frontend",
)

from . import checker_routes  # noqa: E402, F401
from . import checker_staff_routes  # noqa: E402, F401

__all__ = ["checker_bp"]
