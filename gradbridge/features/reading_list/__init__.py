from flask import Blueprint

reading_list_bp = Blueprint(
    "reading_list",
    __name__,
    template_folder="frontend"
)

from . import crossref_routes  # noqa: E402, F401
from . import workspace_routes  # noqa: E402, F401