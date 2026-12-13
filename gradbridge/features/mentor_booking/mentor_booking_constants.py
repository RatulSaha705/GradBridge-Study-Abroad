from datetime import datetime, timedelta, timezone

BDT_OFFSET = timedelta(hours=6)
BDT_TZ = timezone(BDT_OFFSET)
BDT_TZ_NAME = "Asia/Dhaka"

ALLOWED_DURATIONS = [30, 45, 60]

MENTOR_TOPICS = [
    "SOP & LOM strategy",
    "University & program shortlisting",
    "Professor outreach & cold emails",
    "Scholarship & funding advice",
    "CV & research profile review",
    "Visa & pre-departure planning",
    "Interview preparation",
]

COUNTRIES = ["USA", "Canada", "Australia", "Germany"]

COUNTRY_STYLES = {
    "USA": {"bg": "bg-clay-500", "chip": "bg-clay-50 text-clay-700", "code": "USA"},
    "Canada": {"bg": "bg-teal-600", "chip": "bg-teal-50 text-teal-700", "code": "CAN"},
    "Australia": {"bg": "bg-saffron-600", "chip": "bg-saffron-50 text-saffron-700", "code": "AUS"},
    "Germany": {"bg": "bg-moss-500", "chip": "bg-moss-50 text-moss-700", "code": "DEU"},
}

REMINDER_PRESETS = {
    "7d_1d": {
        "label": "7 days and 1 day before",
        "overrides": [
            {"method": "popup", "minutes": 7 * 24 * 60},
            {"method": "popup", "minutes": 24 * 60},
        ],
    },
    "1d": {
        "label": "1 day before",
        "overrides": [{"method": "popup", "minutes": 24 * 60}],
    },
    "none": {
        "label": "No reminders",
        "overrides": [],
    },
}


def utc_to_bdt(dt: datetime) -> datetime:
    """Convert naive UTC datetime from MongoDB to naive BDT (GMT+6) datetime."""
    if not dt:
        return dt
    return dt + BDT_OFFSET


def bdt_to_utc(dt: datetime) -> datetime:
    """Convert naive BDT (GMT+6) datetime to naive UTC datetime for MongoDB."""
    if not dt:
        return dt
    return dt - BDT_OFFSET


def parse_bdt_slot_datetime(date_str: str, time_str: str) -> datetime | None:
    """Parse YYYY-MM-DD and HH:MM in BDT (GMT+6) and return naive UTC datetime."""
    try:
        local_dt = datetime.strptime(f"{date_str.strip()} {time_str.strip()}", "%Y-%m-%d %H:%M")
        return bdt_to_utc(local_dt)
    except ValueError:
        return None


def infer_mentor_country(mentor_doc: dict) -> str:
    """Determine mentor destination country from profile fields for consistent UI badges."""
    prof = mentor_doc.get("profile") or {}
    explicit = (prof.get("country") or prof.get("destination") or "").strip()
    if explicit in COUNTRIES:
        return explicit
    haystack = " ".join([
        str(prof.get("university", "")),
        str(prof.get("study_abroad_background", "")),
        str(prof.get("expertise", "")),
    ]).lower()
    if any(k in haystack for k in ["germany", "munich", "tum", "rwth", "berlin", "daad", "aachen", "stuttgart"]):
        return "Germany"
    if any(k in haystack for k in ["canada", "toronto", "waterloo", "ubc", "mcgill", "alberta", "ontario"]):
        return "Canada"
    if any(k in haystack for k in ["australia", "sydney", "melbourne", "monash", "anu", "unsw", "queensland"]):
        return "Australia"
    return "USA"


def get_country_style(country: str) -> dict:
    return COUNTRY_STYLES.get(country, COUNTRY_STYLES["USA"])


def format_slot_display(start_utc: datetime, end_utc: datetime) -> dict:
    """Return BDT formatted strings for date stubs and slot labels."""
    s_bdt = utc_to_bdt(start_utc)
    e_bdt = utc_to_bdt(end_utc)
    return {
        "month_short": s_bdt.strftime("%b").upper(),
        "day_num": s_bdt.strftime("%d"),
        "weekday_short": s_bdt.strftime("%a"),
        "date_iso": s_bdt.strftime("%Y-%m-%d"),
        "time_24": s_bdt.strftime("%H:%M"),
        "date_label": s_bdt.strftime("%a %d %b"),
        "full_date_label": s_bdt.strftime("%a %d %b %Y"),
        "time_range": f"{s_bdt.strftime('%I:%M %p').lstrip('0')}–{e_bdt.strftime('%I:%M %p').lstrip('0')}",
        "start_label": s_bdt.strftime("%I:%M %p").lstrip("0"),
    }


def mask_email(email: str) -> str:
    if not email:
        return ""
    if len(email) <= 7:
        return email[:2] + "…"
    return email[:7] + "…"