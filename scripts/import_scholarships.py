"""Batch importer: read every URL in scholarship_sources.json and create PENDING suggestions.

Run:  python scripts/import_scholarships.py
Nothing goes live until an admin clicks "Approve & publish".
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from gradbridge import create_app
from gradbridge.features.scholarships.scholarship_auto_import import (
    AutoImportError,
    extract_from_text,
    fetch_page_text,
    page_fingerprint,
)
from gradbridge.features.scholarships.scholarship_suggestions_db import (
    create_auto_suggestion,
    url_already_known,
)

SOURCES_FILE = os.path.join(os.path.dirname(__file__), "scholarship_sources.json")
WAIT_SECONDS = 6  # pause between pages: polite to websites and stays under Gemini's free limit


def main():
    with open(SOURCES_FILE, encoding="utf-8") as f:
        sources = json.load(f)

    added = skipped = failed = 0
    for item in sources:
        url = item["url"].strip()
        country = item.get("country", "")

        if url_already_known(url):
            print(f"SKIP (already in catalog or suggestions): {url}")
            skipped += 1
            continue

        try:
            text = fetch_page_text(url)
            data, evidence, problems = extract_from_text(text, url, country)
        except AutoImportError as e:
            print(f"FAIL {url}\n     -> {e}")
            failed += 1
            time.sleep(WAIT_SECONDS)
            continue

        if problems:
            print(f"SKIP (out of scope) {url}")
            for p in problems:
                print(f"     -> {p}")
            skipped += 1
        else:
            create_auto_suggestion(data, evidence, page_fingerprint(text))
            print(f"ADDED for admin review: {data['title']}")
            added += 1

        time.sleep(WAIT_SECONDS)

    print(f"\nDone. Added {added}, skipped {skipped}, failed {failed}.")


app = create_app()
with app.app_context():
    main()