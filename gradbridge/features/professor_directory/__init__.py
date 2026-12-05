from flask import Blueprint

professor_directory_bp = Blueprint(
    "professor_directory",
    __name__,
    template_folder="frontend"
)

from . import professor_search_routes  # noqa: E402, F401
from . import professor_pipeline_routes  # noqa: E402, F401