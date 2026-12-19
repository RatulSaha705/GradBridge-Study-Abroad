"""Categories students rate when comparing scholarships.

Each vote is 1-5, anchored to the category's own meaning so ratings stay comparable
across scholarships instead of becoming a vague "good/bad" score.
"""

CATEGORY_KEYS = (
    "funding",
    "difficulty",
    "support",
    "living",
    "process",
    "overall",
)

CATEGORIES = {
    "funding": {
        "label": "Funding benefits",
        "icon": "wallet",
        "short": "Funding",
        "help": "How much the award actually covers tuition, stipend and living costs.",
    },
    "difficulty": {
        "label": "Application difficulty",
        "icon": "list-checks",
        "short": "Difficulty",
        "help": "How hard the application was to complete and how selective the process felt.",
    },
    "support": {
        "label": "Student support",
        "icon": "hand-heart",
        "short": "Support",
        "help": "Academic, financial and administrative support you received or saw.",
    },
    "living": {
        "label": "Living experience",
        "icon": "home",
        "short": "Living",
        "help": "Cost of living, campus life and day-to-day experience in the destination.",
    },
    "process": {
        "label": "Application process",
        "icon": "feather",
        "short": "Process",
        "help": "How clear, fair and smooth the application and review process was.",
    },
    "overall": {
        "label": "Overall satisfaction",
        "icon": "star",
        "short": "Overall",
        "help": "Your overall impression of the scholarship as a whole.",
    },
}

# Score scale. 1 = very negative, 5 = very positive. Kept as data so templates and
# the API both render the same anchors.
SCORE_MIN = 1
SCORE_MAX = 5

# Categories with no votes still show the "no data yet" state rather than a zero.
MIN_VOTES_TO_SHOW_RANK = 3

# Drafting limits for free-text comments.
MAX_COMMENT_CHARS = 600

# A user may vote once per scholarship per category.
VIEWER_ROLE = "student"