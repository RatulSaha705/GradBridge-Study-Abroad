from flask import Blueprint

professor_directory_bp = Blueprint(
    "professor_directory",
    __name__,
    template_folder="frontend"
)

from . import professor_search_routes  
from . import professor_pipeline_routes  