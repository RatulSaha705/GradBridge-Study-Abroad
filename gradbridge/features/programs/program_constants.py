# Reuse the approved lists already defined for the scholarship catalog so the
# whole platform uses ONE source of truth for countries and IT subjects.
from ..scholarships.scholarship_constants import (  # noqa: F401
    APPROVED_DESTINATIONS,
    APPROVED_IT_SUBJECTS,
    clean_or_unknown,
)

# Programs are strictly Master's or PhD (no combined value, no undergraduate).
PROGRAM_DEGREE_LEVELS = ["Master's", "PhD"]

GRE_POLICIES = ["Required", "Optional", "Not accepted", "Unknown"]

TUITION_CURRENCIES = ["USD", "CAD", "AUD", "EUR", "Unknown"]

TUITION_PERIODS = ["Per year", "Per semester", "Total program", "Unknown"]

# Equivalence labels (spec: ambiguous equivalence must be marked for
# institutional confirmation).
EQ_CONVERTED = "Converted to universal 4.0 CGPA"
EQ_CONFIRM = "Needs institutional confirmation"
EQ_UNKNOWN = "Unknown"

PROGRAM_SORT_OPTIONS = {
    "name_asc": [("program_name", 1)],
    "institution_asc": [("institution_name", 1), ("program_name", 1)],
    "verified_desc": [("last_verification_date", -1), ("program_name", 1)],
}
