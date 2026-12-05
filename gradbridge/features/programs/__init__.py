from flask import Blueprint

programs_bp = Blueprint(
    "programs",
    __name__,
    url_prefix="/programs",
    template_folder="frontend",
)

from . import program_api_routes  # noqa: E402, F401
from . import program_search_routes  # noqa: E402, F401
from . import program_saved_routes  # noqa: E402, F401
from . import program_admin_routes  # noqa: E402, F401

__all__ = ["programs_bp"]
