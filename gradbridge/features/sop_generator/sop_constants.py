"""Fixed settings for the AI SOP / LOM / CV generator."""

# Document types the student can generate.
DOC_TYPES = {
    "sop": {
        "label": "Statement of Purpose",
        "short": "SOP",
        "icon": "file-text",
        "words": "800-1000 words",
        "guide": (
            "Write a Statement of Purpose in first person, in flowing paragraphs "
            "(no headings, no bullet points). Cover: what sparked the interest in the field, "
            "academic preparation, relevant projects or research, why this programme / scholarship "
            "and destination, and clear short- and long-term career goals, including how the "
            "student will contribute back to Bangladesh."
        ),
    },
    "lom": {
        "label": "Letter of Motivation",
        "short": "LOM",
        "icon": "mail",
        "words": "450-600 words",
        "guide": (
            "Write a Letter of Motivation in first person, formatted as a letter "
            "(greeting such as 'Dear Selection Committee,' and a closing with the student's name). "
            "Focus on motivation for this specific scholarship, fit with its goals, key "
            "achievements and what the student will do with the opportunity."
        ),
    },
    "cv": {
        "label": "Academic CV",
        "short": "CV",
        "icon": "id-card",
        "words": "1-2 pages",
        "guide": (
            "Write an academic CV in plain text with clear section headings in capitals "
            "(e.g. EDUCATION, TEST SCORES, RESEARCH INTERESTS, PROJECTS & ACHIEVEMENTS, SKILLS, "
            "CAREER OBJECTIVE). Use short lines and '-' bullets. Do not write paragraphs of prose."
        ),
    },
}

TONES = {
    "formal": "Formal and professional",
    "confident": "Confident and ambitious",
    "warm": "Warm and personal",
}

# Limits that keep requests and stored documents reasonable.
MAX_INPUT_CHARS = 2000        # each free-text field on the form
MAX_DOC_CHARS = 20000         # one saved version
MAX_VERSIONS = 30             # oldest versions are dropped after this
MAX_INSTRUCTION_CHARS = 300   # "regenerate with instruction"
