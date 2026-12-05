from ..scholarships.scholarship_constants import APPROVED_DESTINATIONS, APPROVED_IT_SUBJECTS

# The four country hubs. Users can never add to this list.
COUNTRY_HUBS = APPROVED_DESTINATIONS

# A post must be about a supported IT subject or about application preparation.
POST_TOPICS = APPROVED_IT_SUBJECTS + [
    "Application Preparation",
    "Scholarships & Funding",
    "Visa & Pre-departure",
]

POST_TYPES = {"question": "Question", "experience": "Experience"}

REPORT_REASONS = [
    "Off topic",
    "Undergraduate admission or unsupported department",
    "Unsupported destination country",
    "Spam or scam",
    "Abuse or harassment",
    "Personal information",
]

TITLE_MAX = 150
BODY_MAX = 5000
COMMENT_MAX = 2000
PAGE_SIZE = 10
