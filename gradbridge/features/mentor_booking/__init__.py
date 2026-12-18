from flask import Blueprint

mentor_booking_bp = Blueprint(
    "mentor_booking",
    __name__,
    template_folder="frontend",
)

from . import student_booking_routes  # noqa: E402, F401
from . import mentor_slot_routes      # noqa: E402, F401
from . import calendar_sync_routes    # noqa: E402, F401