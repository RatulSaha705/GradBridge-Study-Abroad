from flask import Blueprint

connection_requests_bp = Blueprint(
    "connection_requests",
    __name__,
    template_folder="frontend"
)

from . import connection_routes