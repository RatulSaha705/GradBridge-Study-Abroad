"""
Seed approved public FAQ passages for the Gemini Scholarship Information Assistant.
Run from project root:
    python scripts/seed_assistant_faqs.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.db import get_db
from gradbridge.auth_utils import utcnow

FAQ_PASSAGES = [
    {
        "title": "Standard postgraduate application documents",
        "scope_type": "general",
        "scope_value": "",
        "category": "documents",
        "body": (
            "Most international Master's and PhD scholarship applications require official academic "
            "transcripts and degree certificates, an English proficiency report (such as IELTS or TOEFL "
            "unless waived by the university), a Statement of Purpose (SOP) or Letter of Motivation (LOM), "
            "an academic CV, and two or three academic/professional reference letters. Always verify exact "
            "document formats on the official scholarship or university portal."
        ),
        "official_url": "",
        "version": 1,
    },
    {
        "title": "General scholarship deadline & timezone guidance",
        "scope_type": "general",
        "scope_value": "",
        "category": "deadlines",
        "body": (
            "Scholarship deadlines are enforced in the host country's published timezone (not Bangladesh "
            "Standard Time unless explicitly noted). Applicants should submit documents at least 48 hours "
            "before the deadline to allow for portal traffic and referee confirmation emails."
        ),
        "official_url": "",
        "version": 1,
    },
    {
        "title": "Germany (DAAD & public university) application steps",
        "scope_type": "destination",
        "scope_value": "Germany",
        "category": "steps",
        "body": (
            "Public universities in Germany generally charge zero tuition fees per semester (a small "
            "semester contribution applies). Applicants from Bangladesh often apply via uni-assist or "
            "the university's direct portal, and DAAD scholarship tracks require submitting the DAAD "
            "application form along with certified copies and a motivation letter before the listed deadline."
        ),
        "official_url": "https://www.daad.de/en/",
        "version": 1,
    },
    {
        "title": "USA & Canada graduate funding overview",
        "scope_type": "destination",
        "scope_value": "USA",
        "category": "funding",
        "body": (
            "Graduate funding in the USA commonly comes through external fellowships (such as Fulbright) "
            "or university-level Graduate Teaching Assistantships (TA) and Research Assistantships (RA), "
            "which typically cover tuition waivers plus a monthly living stipend."
        ),
        "official_url": "https://bd.usembassy.gov/",
        "version": 1,
    },
    {
        "title": "Canada graduate scholarship & nomination process",
        "scope_type": "destination",
        "scope_value": "Canada",
        "category": "steps",
        "body": (
            "Major Canadian scholarships such as Vanier CGS require nomination by a Canadian university "
            "with an eligible quota. Students apply to the target university's graduate program first "
            "and coordinate internal nomination deadlines with the department."
        ),
        "official_url": "https://vanier.gc.ca/en/home-accueil.html",
        "version": 1,
    },
    {
        "title": "Australia postgraduate scholarship eligibility & coverage",
        "scope_type": "destination",
        "scope_value": "Australia",
        "category": "funding",
        "body": (
            "Australian Government Research Training Program (RTP) and university graduate scholarships "
            "commonly cover full tuition fee offsets, an annual living stipend, and Overseas Student "
            "Health Cover (OSHC) for eligible international research students."
        ),
        "official_url": "https://www.studyaustralia.gov.au/",
        "version": 1,
    },
]


def main():
    app = create_app()
    with app.app_context():
        db = get_db()
        now = utcnow()
        inserted = 0
        for item in FAQ_PASSAGES:
            existing = db.assistant_faqs.find_one({"title": item["title"]})
            if not existing:
                doc = {
                    **item,
                    "status": "published",
                    "created_at": now,
                    "updated_at": now,
                }
                db.assistant_faqs.insert_one(doc)
                inserted += 1
        print(f"Seeded {inserted} approved public FAQ passage(s).")


if __name__ == "__main__":
    main()