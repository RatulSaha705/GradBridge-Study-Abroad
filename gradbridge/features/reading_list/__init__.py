from flask import Blueprint

reading_list_bp = Blueprint(
    "reading_list",
    __name__,
    template_folder="frontend"
)

from . import crossref_routes 
from . import workspace_routes  