from flask import Blueprint

scholarships_bp = Blueprint(
    "scholarships",
    __name__,
    url_prefix="/scholarships",
    template_folder="frontend",
)

from . import scholarship_search_routes  # noqa: E402, F401
from . import scholarship_shortlist_routes  # noqa: E402, F401
from . import scholarship_admin_routes  # noqa: E402, F401
from . import scholarship_mentor_routes  # noqa: E402, F401
from . import scholarship_sync_routes  # noqa: E402, F401
from . import scholarship_comparison_routes  # noqa: E402, F401

__all__ = ["scholarships_bp"]