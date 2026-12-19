"""Weekly re-check: visit every published scholarship's official page.

- Page unchanged       -> update last_verification_date to today.
- Page changed         -> read it again with Gemini; if a real field changed,
                          create a PENDING "update" suggestion showing old -> new.
- First run            -> only saves the page fingerprint.

Run:  python scripts/recheck_scholarships.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.db import get_db
from gradbridge.features.scholarships.scholarship_auto_import import (
    AutoImportError,
    extract_from_text,
    fetch_page_text,
    page_fingerprint,
)
from gradbridge.features.scholarships.scholarship_catalog_db import today_iso
from gradbridge.features.scholarships.scholarship_suggestions_db import create_auto_suggestion

WAIT_SECONDS = 6
WATCHED_FIELDS = [
    "title", "institution", "intake", "degree_level", "subject_tags",
    "funding_coverage", "nationality_restrictions", "deadline", "deadline_timezone",
]
CATALOG_FIELDS = WATCHED_FIELDS + ["destination", "official_url", "notes"]


def _same(a, b) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(a) == sorted(b)
    return str(a or "").strip() == str(b or "").strip()


def main():
    db = get_db()
    scholarships = list(db.scholarships.find({"status": "published", "official_url": {"$regex": "^https?://"}}))
    print(f"Checking {len(scholarships)} published scholarships...\n")

    for s in scholarships:
        sid = str(s["_id"])
        url = s["official_url"]

        try:
            text = fetch_page_text(url)
        except AutoImportError as e:
            print(f"FAIL {s['title']} -> {e}")
            continue

        new_hash = page_fingerprint(text)
        old_hash = s.get("page_hash")

        if not old_hash:
            db.scholarships.update_one({"_id": s["_id"]}, {"$set": {"page_hash": new_hash}})
            print(f"FIRST CHECK (fingerprint saved): {s['title']}")
            continue

        if new_hash == old_hash:
            db.scholarships.update_one({"_id": s["_id"]}, {"$set": {"last_verification_date": today_iso()}})
            print(f"UNCHANGED: {s['title']}")
            continue

        # The page text changed. Skip if an update is already waiting for the admin.
        if db.scholarship_suggestions.find_one({"target_scholarship_id": sid, "status": "pending"}):
            print(f"WAITING (update already pending): {s['title']}")
            continue

        try:
            data, evidence, _problems = extract_from_text(text, url, s.get("destination", ""))
        except AutoImportError as e:
            print(f"FAIL {s['title']} -> {e}")
            time.sleep(WAIT_SECONDS)
            continue

        changes = []
        for field in WATCHED_FIELDS:
            new_value = data.get(field)
            if new_value in ("Unknown", "", []):
                continue  # Gemini could not find it this time: keep the old value
            if not _same(new_value, s.get(field)):
                changes.append({"field": field, "old": s.get(field), "new": new_value})

        if not changes:
            # Only wording/layout changed: remember the new page and mark it verified.
            db.scholarships.update_one(
                {"_id": s["_id"]},
                {"$set": {"page_hash": new_hash, "last_verification_date": today_iso()}},
            )
            print(f"PAGE CHANGED, FIELDS SAME: {s['title']}")
        else:
            updated = {f: s.get(f) for f in CATALOG_FIELDS}
            for c in changes:
                updated[c["field"]] = c["new"]
            updated["last_verification_date"] = today_iso()
            create_auto_suggestion(updated, evidence, new_hash, target_scholarship_id=sid, changes=changes)
            print(f"UPDATE SUGGESTED: {s['title']} ({', '.join(c['field'] for c in changes)})")

        time.sleep(WAIT_SECONDS)


app = create_app()
with app.app_context():
    main()