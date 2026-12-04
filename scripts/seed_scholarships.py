import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.db import get_db
from gradbridge.features.scholarships.scholarship_catalog_db import create_scholarship

SAMPLES = [
    {
        "title": "DAAD EPOS Postgraduate Scholarship (IT & CS)",
        "destination": "Germany",
        "institution": "Multiple German Universities (DAAD)",
        "intake": "Winter 2027",
        "degree_level": "Master's",
        "subject_tags": ["Computer Science", "Data Science", "Software Engineering"],
        "funding_coverage": "Full Funding (Tuition + Stipend)",
        "nationality_restrictions": "Open to Bangladeshi Students (Developing Countries)",
        "deadline": "2027-08-31",
        "deadline_timezone": "Europe/Berlin",
        "official_url": "https://www.daad.de/en/",
        "last_verification_date": "2026-12-01",
        "notes": "Requires relevant professional experience for EPOS tracks.",
    },
    {
        "title": "Fulbright Foreign Student Program — Bangladesh",
        "destination": "USA",
        "institution": "US Partner Universities",
        "intake": "Fall 2027",
        "degree_level": "Master's",
        "subject_tags": ["Computer Science", "Artificial Intelligence & ML", "Cybersecurity"],
        "funding_coverage": "Full Funding (Tuition + Stipend)",
        "nationality_restrictions": "Bangladeshi Citizens Only",
        "deadline": "2027-05-15",
        "deadline_timezone": "Asia/Dhaka",
        "official_url": "https://bd.usembassy.gov/",
        "last_verification_date": "2026-12-02",
        "notes": "Administered locally for Bangladeshi applicants.",
    },
    {
        "title": "Vanier Canada Graduate Scholarships",
        "destination": "Canada",
        "institution": "Eligible Canadian Universities",
        "intake": "Fall 2027",
        "degree_level": "PhD",
        "subject_tags": ["Artificial Intelligence & ML", "Cloud & Distributed Systems"],
        "funding_coverage": "Full Funding (Tuition + Stipend)",
        "nationality_restrictions": "All Nationalities (University Nomination Required)",
        "deadline": "2027-10-30",
        "deadline_timezone": "America/Toronto",
        "official_url": "https://vanier.gc.ca/en/home-accueil.html",
        "last_verification_date": "2026-12-01",
        "notes": "Must be nominated by a Canadian institution with a Vanier quota.",
    },
    {
        "title": "Australia Awards Scholarships",
        "destination": "Australia",
        "institution": "Australian Participating Universities",
        "intake": "Semester 1 2027",
        "degree_level": "Master's",
        "subject_tags": ["Information Systems", "Cybersecurity", "Data Science"],
        "funding_coverage": "Full Funding (Tuition + Stipend)",
        "nationality_restrictions": "Bangladeshi Citizens",
        "deadline": "2027-04-30",
        "deadline_timezone": "Australia/Sydney",
        "official_url": "https://www.dfat.gov.au/people-to-people/australia-awards",
        "last_verification_date": "2026-12-01",
        "notes": "",
    },
    {
        "title": "University of Waterloo CS Graduate Entrance Award",
        "destination": "Canada",
        "institution": "University of Waterloo",
        "intake": "",  # Intentionally blank -> saved as 'Unknown'
        "degree_level": "Master's & PhD",
        "subject_tags": ["Computer Science", "Robotics & Computer Vision"],
        "funding_coverage": "Partial Funding",
        "nationality_restrictions": "",  # Intentionally blank -> 'Unknown'
        "deadline": "2027-02-01",
        "deadline_timezone": "",  # Intentionally blank -> 'Unknown'
        "official_url": "https://uwaterloo.ca/graduate-studies-postdoctoral-affairs/",
        "last_verification_date": "2026-12-01",
        "notes": "Demonstrates explicit Unknown fields when source omits details.",
    },
    {
        "title": "Archived/Expired Sample — Fall 2026 IT Fellowship",
        "destination": "USA",
        "institution": "Example US Tech Institute",
        "intake": "Fall 2026",
        "degree_level": "PhD",
        "subject_tags": ["Computer Networks"],
        "funding_coverage": "Full Tuition Waiver",
        "nationality_restrictions": "All Nationalities",
        "deadline": "2026-01-15",  # Expired! Hidden by default
        "deadline_timezone": "America/New_York",
        "official_url": "https://example.edu/fellowship",
        "last_verification_date": "2025-11-10",
        "notes": "Used to verify expired-listing exclusion by default.",
    },
]

app = create_app()
with app.app_context():
    if get_db().scholarships.count_documents({}) > 0:
        print("Scholarships already seeded. Skipping.")
    else:
        for s in SAMPLES:
            create_scholarship(s, "seed@gradbridge.local")
        print(f"Seeded {len(SAMPLES)} sample scholarships!")