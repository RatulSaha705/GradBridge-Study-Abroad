from flask import Blueprint

communities_bp = Blueprint(
    "communities",
    __name__,
    url_prefix="/communities",
    template_folder="frontend",
)

from . import community_security  # noqa: E402, F401
from . import community_hub_routes  # noqa: E402, F401
from . import community_post_routes  # noqa: E402, F401
from . import community_admin_routes  # noqa: E402, F401

__all__ = ["communities_bp"]
