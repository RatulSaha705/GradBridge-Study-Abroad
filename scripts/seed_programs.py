import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.db import get_db
from gradbridge.features.programs.program_directory_db import (
    parse_institution, create_institution, parse_program, create_program,
)

# SAMPLE DATA for demo/testing only - verify real requirements on the official link.
INSTITUTIONS = [
    {"name": "Technical University of Munich", "country": "Germany", "city": "Munich", "website": "https://www.tum.de"},
    {"name": "University of Waterloo", "country": "Canada", "city": "Waterloo", "website": "https://uwaterloo.ca"},
    {"name": "University of Melbourne", "country": "Australia", "city": "Melbourne", "website": "https://www.unimelb.edu.au"},
    {"name": "Carnegie Mellon University", "country": "USA", "city": "Pittsburgh", "website": "https://www.cmu.edu"},
]

PROGRAMS = [
    {
        "institution": "Technical University of Munich",
        "program_name": "MSc Informatics",
        "degree_level": "Master's",
        "subject_tags": ["Computer Science", "Artificial Intelligence & ML"],
        "intake": "Winter 2027",
        "original_grade_requirement": "German grade 2.5 or better (ECTS conversion applies)",
        "min_cgpa_4": "",
        "equivalence_ambiguous": "1",
        "ielts_min": "6.5",
        "gre_policy": "Optional",
        "test_validity_years": "2",
        "prerequisite_subjects": "Algorithms, Databases, Discrete Mathematics",
        "tuition_amount": "0", "tuition_currency": "EUR", "tuition_period": "Per semester",
        "entry_requirements": "SAMPLE DATA - verify on the official page.",
        "source_url": "https://www.tum.de/en/studies",
        "last_verification_date": "2026-12-01",
    },
    {
        "institution": "University of Waterloo",
        "program_name": "MMath Computer Science",
        "degree_level": "Master's",
        "subject_tags": ["Computer Science", "Data Science"],
        "intake": "Fall 2027",
        "original_grade_requirement": "B+ average (about 78%) in the last two years",
        "min_cgpa_4": "3.3",
        "ielts_min": "7.0",
        "gre_policy": "Not accepted",
        "test_validity_years": "2",
        "prerequisite_subjects": "Data Structures, Algorithms",
        "tuition_amount": "", "tuition_currency": "CAD", "tuition_period": "Unknown",
        "entry_requirements": "SAMPLE DATA - verify on the official page.",
        "source_url": "https://uwaterloo.ca/computer-science/graduate-studies",
        "last_verification_date": "2026-12-01",
    },
    {
        "institution": "University of Melbourne",
        "program_name": "Master of Science (Computer Science)",
        "degree_level": "Master's",
        "subject_tags": ["Computer Science", "Cybersecurity"],
        "intake": "Semester 1 2027",
        "original_grade_requirement": "Equivalent of a H2B average",
        "min_cgpa_4": "3.0",
        "ielts_min": "6.5",
        "gre_policy": "Unknown",
        "test_validity_years": "2",
        "prerequisite_subjects": "Programming, Algorithms",
        "tuition_amount": "50000", "tuition_currency": "AUD", "tuition_period": "Per year",
        "entry_requirements": "SAMPLE DATA - verify on the official page.",
        "source_url": "https://study.unimelb.edu.au/find/courses/graduate",
        "last_verification_date": "2026-12-01",
    },
    {
        "institution": "Carnegie Mellon University",
        "program_name": "PhD in Computer Science",
        "degree_level": "PhD",
        "subject_tags": ["Computer Science", "Artificial Intelligence & ML", "Robotics & Computer Vision"],
        "intake": "Fall 2027",
        "original_grade_requirement": "Strong research background; GPA not fixed",
        "min_cgpa_4": "",
        "ielts_min": "",
        "gre_policy": "Optional",
        "prerequisite_subjects": "",
        "tuition_amount": "", "tuition_currency": "USD", "tuition_period": "Unknown",
        "entry_requirements": "SAMPLE DATA - verify on the official page.",
        "source_url": "https://csd.cs.cmu.edu/academics/doctoral/admissions",
        "last_verification_date": "2026-12-01",
    },
]

app = create_app()
with app.app_context():
    db = get_db()
    if db.programs.count_documents({}) > 0:
        print("Programs already seeded. Skipping.")
        sys.exit(0)

    ids = {}
    for inst in INSTITUTIONS:
        clean, errors = parse_institution(inst)
        if errors:
            print("Institution error:", errors)
            continue
        ids[inst["name"]] = create_institution(clean, "seed@gradbridge.local")

    count = 0
    for row in PROGRAMS:
        data = dict(row, institution_id=ids.get(row["institution"], ""))
        clean, errors = parse_program(data)
        if errors:
            print("Program error:", row["program_name"], errors)
            continue
        create_program(clean, "seed@gradbridge.local")
        count += 1
    print(f"Seeded {len(ids)} institutions and {count} sample programs!")