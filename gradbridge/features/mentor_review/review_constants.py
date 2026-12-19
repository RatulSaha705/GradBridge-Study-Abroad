"""Fixed settings for Mentor SOP / CV Rubric Review."""

# What the student can send.
DOC_KINDS = {
    "sop": "Statement of Purpose",
    "cv": "CV / Resume",
}

# The rubric: each criterion is scored 1-10 by the mentor (total out of 50).
RUBRIC = [
    ("clarity", "Clarity", "Easy to read, clear sentences, no confusing parts"),
    ("relevance", "Relevance", "Content fits the programme and field"),
    ("achievements", "Achievements", "Concrete, well-presented results and evidence"),
    ("structure", "Structure", "Logical order, strong opening and closing"),
    ("fit", "Scholarship fit", "Matches the scholarship's goals and criteria"),
]
SCORE_MIN, SCORE_MAX = 1, 10
MAX_TOTAL = SCORE_MAX * len(RUBRIC)

# Status keys stored in MongoDB -> label and colour for the UI.
STATUSES = {
    "awaiting_payment": {"label": "Awaiting payment", "color": "saffron", "icon": "wallet"},
    "submitted": {"label": "Submitted", "color": "teal", "icon": "send"},
    "in_review": {"label": "In review", "color": "steel", "icon": "loader"},
    "reviewed": {"label": "Reviewed", "color": "moss", "icon": "circle-check"},
    "cancelled": {"label": "Cancelled", "color": "sand", "icon": "circle-x"},
}
# Order shown on the student's progress timeline.
TIMELINE = ["submitted", "in_review", "reviewed"]

# Uploads.
ALLOWED_EXTENSIONS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_FILE_MB = 5
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024

# Text limits.
MAX_NOTE_CHARS = 1000
MAX_CRITERION_COMMENT_CHARS = 500
MAX_FEEDBACK_CHARS = 4000

# Mentor review fee (BDT). 0 = free review, no payment step.
FEE_MIN, FEE_MAX = 0, 2000
