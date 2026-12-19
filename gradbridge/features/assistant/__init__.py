from flask import Blueprint

assistant_bp = Blueprint(
    "assistant",
    __name__,
    template_folder="frontend",
)

from . import assistant_routes  # noqa: E402, F401