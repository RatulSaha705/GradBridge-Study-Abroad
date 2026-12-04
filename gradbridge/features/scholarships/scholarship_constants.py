APPROVED_DESTINATIONS = ["USA", "Canada", "Australia", "Germany"]

APPROVED_DEGREE_LEVELS = ["Master's", "PhD", "Master's & PhD"]

APPROVED_IT_SUBJECTS = [
    "Computer Science",
    "Artificial Intelligence & ML",
    "Data Science",
    "Cybersecurity",
    "Software Engineering",
    "Computer Networks",
    "Cloud & Distributed Systems",
    "Human-Computer Interaction",
    "Robotics & Computer Vision",
    "Information Systems",
]

FUNDING_OPTIONS = [
    "Full Funding (Tuition + Stipend)",
    "Full Tuition Waiver",
    "Partial Funding",
    "Research Assistantship / Stipend",
    "Unknown",
]


def clean_or_unknown(value: str) -> str:
    """Keep missing requirements explicitly marked as 'Unknown' per spec."""
    text = (value or "").strip()
    return text if text else "Unknown"