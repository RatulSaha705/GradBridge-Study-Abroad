from flask import Blueprint

admin_panel_bp = Blueprint(
    "admin_panel",
    __name__,
    url_prefix="/admin",
    template_folder="frontend",
)

# Register each admin task's route module onto this blueprint
from . import admin_verification_routes  # noqa: E402, F401
from . import admin_users_routes  # noqa: E402, F401
from . import admin_activity_routes  # noqa: E402, F401

__all__ = ["admin_panel_bp"]