"""Application, Document Readiness, and Offer Manager feature package."""

from flask import Blueprint

applications_bp = Blueprint(
    "applications",
    __name__,
    url_prefix="/applications",
    template_folder="frontend",
)

from . import application_routes  # noqa: E402, F401