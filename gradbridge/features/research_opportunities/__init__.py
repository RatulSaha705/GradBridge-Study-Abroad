from flask import Blueprint

research_opportunities_bp = Blueprint(
    "research_opportunities",
    __name__,
    template_folder="frontend"
)

from . import opportunity_routes