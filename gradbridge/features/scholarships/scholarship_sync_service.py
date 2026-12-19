"""Admin-triggered sync: import from saved source links and re-check published scholarships.

Every function handles ONE item, so each admin click finishes quickly
(Vercel stops a request after a time limit, so never loop over everything at once).
"""

from bson import ObjectId

from ...db import get_db
from ...auth_utils import utcnow
from .scholarship_auto_import import (
    AutoImportError,
    extract_from_text,
    fetch_page_text,
    page_fingerprint,
)
from .scholarship_catalog_db import today_iso
from .scholarship_constants import APPROVED_DESTINATIONS
from .scholarship_suggestions_db import create_auto_suggestion, url_already_known

WATCHED_FIELDS = [
    "title", "institution", "intake", "degree_level", "subject_tags",
    "funding_coverage", "nationality_restrictions", "deadline", "deadline_timezone",
]
CATALOG_FIELDS = WATCHED_FIELDS + ["destination", "official_url", "notes"]


# ------------------------------------------------------------ Source links (saved in MongoDB)

def list_sources():
    docs = list(get_db().scholarship_sources.find().sort([("country", 1), ("created_at", -1)]))
    for d in docs:
        d["id"] = str(d["_id"])
    return docs


def add_source(url: str, country: str, admin_email: str):
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return "Please enter a full link that starts with https://"
    if country not in APPROVED_DESTINATIONS:
        return "Choose USA, Canada, Australia or Germany."
    if get_db().scholarship_sources.find_one({"url": url}):
        return "This link is already in the list."
    get_db().scholarship_sources.insert_one({
        "url": url, "country": country, "added_by": admin_email,
        "last_result": "Not imported yet", "last_run_at": None, "created_at": utcnow(),
    })
    return None


def delete_source(source_id: str):
    get_db().scholarship_sources.delete_one({"_id": ObjectId(source_id)})


def _save_result(source_id, text):
    get_db().scholarship_sources.update_one(
        {"_id": ObjectId(source_id)}, {"$set": {"last_result": text, "last_run_at": utcnow()}}
    )


def import_source(source_id: str) -> tuple[str, str]:
    """Import ONE source link. Returns (flash_category, message)."""
    src = get_db().scholarship_sources.find_one({"_id": ObjectId(source_id)})
    if not src:
        return "error", "Source not found."
    url = src["url"]

    if url_already_known(url):
        _save_result(source_id, "Already in catalog or suggestions")
        return "warning", "This page is already in the catalog or suggestions."
    try:
        text = fetch_page_text(url)
        data, evidence, problems = extract_from_text(text, url, src.get("country", ""))
    except AutoImportError as e:
        _save_result(source_id, f"Failed: {e}")
        return "error", str(e)

    if problems:
        _save_result(source_id, "Skipped: " + " ".join(problems))
        return "warning", "Skipped: " + " ".join(problems)

    create_auto_suggestion(data, evidence, page_fingerprint(text))
    _save_result(source_id, f"Added for review: {data['title']}")
    return "success", f"Added '{data['title']}' to pending suggestions. Review it below."


# ------------------------------------------------------------ Re-check published scholarships

def _same(a, b) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(a) == sorted(b)
    return str(a or "").strip() == str(b or "").strip()


def recheck_scholarship(scholarship_id: str) -> tuple[str, str]:
    """Re-read ONE scholarship's official page. Returns (flash_category, message)."""
    db = get_db()
    s = db.scholarships.find_one({"_id": ObjectId(scholarship_id)})
    if not s:
        return "error", "Scholarship not found."
    url = s.get("official_url") or ""
    if not url.startswith(("http://", "https://")):
        return "warning", f"'{s['title']}' has no official link to check."

    try:
        text = fetch_page_text(url)
    except AutoImportError as e:
        db.scholarships.update_one({"_id": s["_id"]}, {"$set": {"last_check_result": f"Failed: {e}"}})
        return "error", f"'{s['title']}': {e}"

    new_hash = page_fingerprint(text)

    if s.get("page_hash") == new_hash:
        db.scholarships.update_one(
            {"_id": s["_id"]},
            {"$set": {"last_verification_date": today_iso(), "last_check_result": "Unchanged"}},
        )
        return "success", f"'{s['title']}' is unchanged. Marked as verified today."

    if db.scholarship_suggestions.find_one({"target_scholarship_id": scholarship_id, "status": "pending"}):
        return "warning", f"'{s['title']}' already has an update waiting for review."

    try:
        data, evidence, _problems = extract_from_text(text, url, s.get("destination", ""))
    except AutoImportError as e:
        return "error", f"'{s['title']}': {e}"

    changes = []
    for field in WATCHED_FIELDS:
        new_value = data.get(field)
        if new_value in ("Unknown", "", []):
            continue  # not found this time: keep the old value
        if not _same(new_value, s.get(field)):
            changes.append({"field": field, "old": s.get(field), "new": new_value})

    if not changes:
        db.scholarships.update_one(
            {"_id": s["_id"]},
            {"$set": {"page_hash": new_hash, "last_verification_date": today_iso(),
                      "last_check_result": "Checked, no field changes"}},
        )
        return "success", f"'{s['title']}' checked: no field changes. Marked as verified today."

    updated = {f: s.get(f) for f in CATALOG_FIELDS}
    for c in changes:
        updated[c["field"]] = c["new"]
    updated["last_verification_date"] = today_iso()
    create_auto_suggestion(updated, evidence, new_hash, target_scholarship_id=scholarship_id, changes=changes)
    db.scholarships.update_one({"_id": s["_id"]}, {"$set": {"last_check_result": "Update waiting for review"}})
    names = ", ".join(c["field"].replace("_", " ") for c in changes)
    return "warning", f"'{s['title']}' changed ({names}). An update is waiting for your approval."


def scholarships_for_recheck():
    """Published scholarships, least recently verified first."""
    docs = list(get_db().scholarships.find({"status": "published"}).sort("last_verification_date", 1))
    for d in docs:
        d["id"] = str(d["_id"])
    return docs