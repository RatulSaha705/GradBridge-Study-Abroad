"""Constants, statuses, default checklists, and formatting helpers for Applications."""

from datetime import date, datetime

# Student-reported application statuses (B5-P06 / B5-P07)
APPLICATION_STATUSES = [
    ("preparing", "Preparing", "sand"),
    ("submitted", "Submitted", "teal"),
    ("interview", "Interview", "saffron"),
    ("offer_conditional", "Offer · conditional", "saffron"),
    ("offer_unconditional", "Offer · unconditional", "moss"),
    ("rejected", "Rejected", "brick"),
    ("withdrawn", "Withdrawn", "sand"),
]

STATUS_MAP = {
    code: {"code": code, "label": label, "tone": tone}
    for code, label, tone in APPLICATION_STATUSES
}

OFFER_STATUS_CODES = {"offer_conditional", "offer_unconditional"}
CLOSED_STATUS_CODES = {"rejected", "withdrawn"}

# Student-reported referee recommendation statuses
REFEREE_STATUSES = [
    ("not_asked", "Not asked", "sand"),
    ("requested", "Requested", "saffron"),
    ("submitted", "Submitted", "moss"),
]

REFEREE_STATUS_MAP = {
    code: {"code": code, "label": label, "tone": tone}
    for code, label, tone in REFEREE_STATUSES
}

# Student offer decisions (B5-P08)
OFFER_DECISIONS = [
    ("undecided", "Undecided"),
    ("accept", "Accept"),
    ("decline", "Decline"),
]

OFFER_DECISION_MAP = dict(OFFER_DECISIONS)

# Starter checklist items added when creating a new application
DEFAULT_CHECKLIST_ITEMS = [
    {"label": "Statement of Purpose (SOP)", "required": True, "doc_type_hint": "sop"},
    {"label": "Letter of Motivation (LOM)", "required": False, "doc_type_hint": "lom"},
    {"label": "Academic CV / Resume", "required": True, "doc_type_hint": "cv"},
    {"label": "Official Academic Transcripts", "required": True, "doc_type_hint": ""},
    {"label": "English Proficiency Score (IELTS / TOEFL)", "required": True, "doc_type_hint": ""},
    {"label": "Recommendation Letters (2–3 Referees)", "required": True, "doc_type_hint": ""},
    {"label": "Valid Passport / National ID Copy", "required": True, "doc_type_hint": ""},
]

# Country badge tones aligned with GradBridge destination colors
DESTINATION_TONES = {
    "usa": "bg-steel-50 text-steel-700 border-steel-200",
    "united states": "bg-steel-50 text-steel-700 border-steel-200",
    "canada": "bg-brick-50 text-brick-700 border-brick-200",
    "germany": "bg-saffron-50 text-saffron-800 border-saffron-200",
    "australia": "bg-teal-50 text-teal-700 border-teal-200",
    "uk": "bg-steel-50 text-steel-700 border-steel-200",
    "united kingdom": "bg-steel-50 text-steel-700 border-steel-200",
}


def get_destination_badge_class(country: str) -> str:
    key = (country or "").strip().lower()
    return DESTINATION_TONES.get(key, "bg-sand-100 text-sand-700 border-sand-200")


def parse_iso_date(date_str: str):
    """Parse YYYY-MM-DD into a date object, or return None."""
    if not date_str:
        return None
    try:
        return datetime.strptime(str(date_str).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def days_until(date_str: str):
    """Return integer days from today until date_str (negative if past), or None."""
    target = parse_iso_date(date_str)
    if not target:
        return None
    return (target - date.today()).days


def format_bdt(amount) -> str:
    """Format numeric BDT value as ৳1,234,567."""
    if amount is None or amount == "":
        return "—"
    try:
        num = int(round(float(amount)))
        return f"৳{num:,}"
    except (ValueError, TypeError):
        return "—"