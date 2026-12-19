"""Mentor SOP / CV Rubric Review feature package (bKash Payment Gateway sandbox)."""

from .review_student_routes import review_bp
from . import review_mentor_routes  # noqa: E402,F401  (registers the mentor routes on review_bp)

__all__ = ["review_bp"]
