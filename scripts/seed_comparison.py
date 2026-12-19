"""Seed sample scholarship-comparison votes and comments so the feature can be tried.

Creates a handful of dummy students, votes for them on several scholarships and
adds comments. Safe to re-run: it clears the comparison collections first.

Usage: python scripts/seed_comparison.py [--clear]
"""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.db import get_db
from gradbridge.features.scholarships.comparison_constants import CATEGORY_KEYS
from gradbridge.features.scholarships.comparison_db import ensure_indexes, cast_vote, add_comment
from gradbridge.features.scholarships.scholarship_catalog_db import search_scholarships

STUDENTS = [
    ("comparison.seed.1@gradbridge.local", "Abu Nayeem"),
    ("comparison.seed.2@gradbridge.local", "Tasfia Rahman"),
    ("comparison.seed.3@gradbridge.local", "Mehedi Hasan"),
    ("comparison.seed.4@gradbridge.local", "Nusrat Jahan"),
]

# Per-scholarship score pattern across the six categories, plus a few comments.
VOTES = [
    {
        "title_contains": "DAAD",
        "scores": {"funding": 5, "difficulty": 4, "support": 5, "living": 4, "process": 4, "overall": 5},
        "comments": {
            "funding": "Covered tuition, flights and a monthly stipend. Much more than I expected.",
            "process": "The portal was slow at peak season but nothing was hidden from me.",
        },
    },
    {
        "title_contains": "Fulbright",
        "scores": {"funding": 5, "difficulty": 5, "support": 5, "living": 3, "process": 4, "overall": 4},
        "comments": {
            "difficulty": "Extremely competitive interviews and a long timeline, but worth it.",
            "support": "The advising team was genuinely responsive after acceptance.",
        },
    },
    {
        "title_contains": "Vanier",
        "scores": {"funding": 5, "difficulty": 5, "support": 4, "living": 4, "process": 3, "overall": 5},
        "comments": {
            "process": "Nomination through my university added an extra approval step.",
            "overall": "Strong stipend and a research allowance; bureaucracy was slow.",
        },
    },
    {
        "title_contains": "Australia Awards",
        "scores": {"funding": 5, "difficulty": 5, "support": 4, "living": 4, "process": 4, "overall": 4},
        "comments": {
            "living": "Sydney living costs are high but the award includes allowances.",
        },
    },
]


def _ensure_user(email: str, name: str):
    col = get_db().users
    user = col.find_one({"email": email})
    if user:
        return user
    result = col.insert_one({
        "email": email,
        "name": name,
        "role": "student",
        "is_verified": False,
        "is_active": True,
        "created_at": __import__("datetime").datetime.utcnow(),
    })
    return col.find_one({"_id": result.inserted_id})


def main():
    app = create_app()
    with app.app_context():
        ensure_indexes()
        scholarships = search_scholarships(include_expired=True)
        if len(scholarships) < 2:
            print("Not enough published scholarships to seed. Run scripts/seed_scholarships.py first.")
            return

        users = [_ensure_user(email, name) for email, name in STUDENTS]
        # Fresh demo data on each run.
        get_db().comparison_votes.delete_many({})
        get_db().comparison_comments.delete_many({})

        for entry in VOTES:
            matches = [s for s in scholarships if entry["title_contains"].lower() in s["title"].lower()]
            if not matches:
                print(f"Skipping '{entry['title_contains']}': no matching scholarship found.")
                continue
            scholarship = matches[0]
            for index, user in enumerate(users[:3]):
                for category, score in entry["scores"].items():
                    if category not in CATEGORY_KEYS:
                        continue
                    # Vary scores slightly per voter so distributions look real.
                    jitter = 0 if index == 0 else (1 if index == 1 and score < 5 else -1 if index == 2 and score > 1 else 0)
                    cast_vote(str(user["_id"]), scholarship["id"], category, max(1, min(5, score + jitter)))
                # Add one comment per category that has a seeded line.
                for cat, text in entry["comments"].items():
                    if cat in CATEGORY_KEYS:
                        add_comment(str(user["_id"]), scholarship["id"], cat, text)

        print(f"Seeded comparison votes/comments across {len(VOTES)} scholarships.")


if __name__ == "__main__":
    main()