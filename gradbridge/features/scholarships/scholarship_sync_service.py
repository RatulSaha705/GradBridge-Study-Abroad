"""One-click sync: keep every published scholarship up to date with its official page.

For each published scholarship (ONE per request, so Vercel's time limit is never hit):
  1. download its official page   -> cannot read it? skip it and keep the saved data,
  2. same page fingerprint as last time -> nothing changed, mark it verified today,
  3. page changed -> Gemini compares the page with our saved record,
  4. Python checks every new value; only valid, real changes are saved to the database.

The browser calls sync_step() again and again until the run is done.
"""

import json
import re
from datetime import date

from bson import ObjectId
from flask import current_app

from ...auth_utils import utcnow
from ...db import get_db
from .scholarship_auto_import import (
    DATE_RE,
    AutoImportError,
    GeminiLimitError,
    _ask_gemini,
    fetch_page_text,
    page_fingerprint,
)
from .scholarship_catalog_db import today_iso
from .scholarship_constants import APPROVED_DEGREE_LEVELS, APPROVED_IT_SUBJECTS, FUNDING_OPTIONS

SYNC_FIELDS = [
    "title", "institution", "intake", "degree_level", "subject_tags",
    "funding_coverage", "nationality_restrictions", "deadline", "deadline_timezone",
]
MAX_TEXT = {"title": 200, "institution": 200, "intake": 80, "nationality_restrictions": 300}
TIMEZONE_RE = re.compile(r"^(UTC|[A-Za-z]+(/[A-Za-z0-9_+\-]+)+)$")
HISTORY_LIMIT = 10     # change records kept on each scholarship
MAX_TRIES = 2          # a scholarship whose step crashed this many times is skipped
MAX_LIMIT_WAITS = 3    # Gemini limit hit this many times in a row -> stop the run

COMPARE_SYSTEM = (
    "You compare a saved scholarship record with its official web page. "
    "Use ONLY what the page text says. Never guess. Return JSON only."
)


# ------------------------------------------------------------ 1. Ask Gemini what changed

def _compare_prompt(page_text: str, url: str, scholarship: dict) -> str:
    record = {f: scholarship.get(f) for f in SYNC_FIELDS}
    return f"""Our database has this record for the scholarship whose official page is {url}:
{json.dumps(record, ensure_ascii=False, indent=1, default=str)}

Read the official page text below and return ONE JSON object with:
- "same_scholarship": true if the page is still about this same scholarship, otherwise false.
- "fields": an object with exactly the keys of the record. For each key:
    * return the saved value EXACTLY as it is if the page agrees with it or does not mention it;
    * return a new value ONLY if the page clearly states something different.
  Allowed values:
    degree_level: one of {APPROVED_DEGREE_LEVELS}
    funding_coverage: one of {FUNDING_OPTIONS}
    subject_tags: a list chosen only from {APPROVED_IT_SUBJECTS}, or ["ALL"] if every field may apply
    deadline: the next application deadline as YYYY-MM-DD; never guess the year
    deadline_timezone: an IANA timezone such as "Europe/Berlin"
- "evidence": an object with a short quote (at most 20 words) from the page for every key you changed.

PAGE TEXT:
{page_text}
"""


# ------------------------------------------------------------ 2. Check every value in Python

def _clean_value(field: str, value):
    """Return a safe value for the field, or None if it must not be saved."""
    if field == "subject_tags":
        if not isinstance(value, list):
            return None
        if "ALL" in value:
            return list(APPROVED_IT_SUBJECTS)
        tags = [t for t in APPROVED_IT_SUBJECTS if t in value]  # approved ones, in our order
        return tags or None

    if not isinstance(value, str):
        return None
    value = re.sub(r"\s+", " ", value).strip()
    if not value or value.lower() == "unknown":
        return None  # the page does not say: keep what we have

    if field == "degree_level":
        return value if value in APPROVED_DEGREE_LEVELS else None
    if field == "funding_coverage":
        return value if value in FUNDING_OPTIONS else None
    if field == "deadline":
        if not DATE_RE.match(value):
            return None
        try:
            year = date.fromisoformat(value).year
        except ValueError:
            return None
        return value if 2000 <= year <= date.today().year + 5 else None
    if field == "deadline_timezone":
        return value if TIMEZONE_RE.match(value) else None
    return value if len(value) <= MAX_TEXT.get(field, 300) else None


def _same(old, new) -> bool:
    if isinstance(old, list) or isinstance(new, list):
        return sorted(old or []) == sorted(new or [])
    norm = lambda v: re.sub(r"\s+", " ", str(v or "")).strip().casefold()
    return norm(old) == norm(new)


# ------------------------------------------------------------ 3. Sync ONE scholarship

def _mark(scholarship_id, result: str, verified: bool = False, extra: dict = None):
    fields = {"last_check_result": result, "last_synced_at": utcnow()}
    if verified:
        fields["last_verification_date"] = today_iso()
    fields.update(extra or {})
    get_db().scholarships.update_one({"_id": scholarship_id}, {"$set": fields})


def sync_one(scholarship_id: str) -> tuple[str, str]:
    """Bring one scholarship up to date. Returns (kind, message).

    kind is "updated", "unchanged" or "skipped".
    Raises GeminiLimitError so the caller can wait and try the same one again.
    """
    db = get_db()
    s = db.scholarships.find_one({"_id": ObjectId(scholarship_id)})
    if not s or s.get("status") != "published":
        return "skipped", "Skipped a scholarship that is no longer published."
    title = s.get("title") or "Untitled"
    url = (s.get("official_url") or "").strip()

    if not url.startswith(("http://", "https://")):
        _mark(s["_id"], "Skipped: no official link")
        return "skipped", f"'{title}': skipped (no official link)."

    try:
        text = fetch_page_text(url)
    except AutoImportError as e:
        _mark(s["_id"], f"Skipped: {e}")
        return "skipped", f"'{title}': skipped ({e})"

    new_hash = page_fingerprint(text)
    if s.get("page_hash") == new_hash:
        _mark(s["_id"], "No changes", verified=True)
        return "unchanged", f"'{title}': official page unchanged."

    try:
        raw = _ask_gemini(_compare_prompt(text, url, s), system=COMPARE_SYSTEM)
    except GeminiLimitError:
        raise
    except AutoImportError as e:
        _mark(s["_id"], f"Skipped: {e}")
        return "skipped", f"'{title}': skipped ({e})"

    if raw.get("same_scholarship") is False:
        _mark(s["_id"], "Skipped: the official page no longer describes this scholarship")
        return "skipped", f"'{title}': skipped (the page no longer describes this scholarship)."

    found = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    changes = []
    for field in SYNC_FIELDS:
        if field not in found:
            continue
        new_value = _clean_value(field, found[field])
        if new_value is not None and not _same(s.get(field), new_value):
            changes.append({"field": field, "old": s.get(field), "new": new_value})

    if not changes:
        _mark(s["_id"], "No changes", verified=True, extra={"page_hash": new_hash})
        return "unchanged", f"'{title}': page text changed, but the details are the same."

    quotes = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
    evidence = {c["field"]: str(quotes.get(c["field"], ""))[:300] for c in changes}
    history = list(s.get("sync_history") or [])[-(HISTORY_LIMIT - 1):]
    history.append({"at": utcnow(), "changes": changes, "evidence": evidence})

    names = ", ".join(c["field"].replace("_", " ") for c in changes)
    update = {c["field"]: c["new"] for c in changes}
    update.update({"page_hash": new_hash, "sync_history": history,
                   "updated_at": utcnow(), "updated_by": "auto-sync"})
    _mark(s["_id"], f"Updated: {names}", verified=True, extra=update)
    return "updated", f"'{update.get('title', title)}': updated {names}."


# ------------------------------------------------------------ 4. A run = one scholarship per step

def start_sync(admin_email: str) -> tuple[str, int]:
    """Make the list of published scholarships to sync, least recently verified first."""
    db = get_db()
    ids = [str(d["_id"]) for d in db.scholarships.find({"status": "published"}).sort("last_verification_date", 1)]
    res = db.scholarship_sync_runs.insert_one({
        "started_by": admin_email, "started_at": utcnow(), "status": "running",
        "queue": ids, "pos": 0, "tries": 0, "limit_waits": 0,
        "updated": 0, "unchanged": 0, "skipped": 0,
    })
    return str(res.inserted_id), len(ids)


def _summary(run) -> str:
    return (f"{run['updated']} updated, {run['unchanged']} already up to date, "
            f"{run['skipped']} skipped (page could not be read).")


def _finish(run, status: str, message: str) -> dict:
    get_db().scholarship_sync_runs.update_one(
        {"_id": run["_id"]}, {"$set": {"status": status, "finished_at": utcnow(), "message": message}}
    )
    return {"done": True, "message": message, "wait": 0}


def sync_step(run_id: str) -> dict:
    """Sync the next scholarship of the run.

    Returns {"done", "message", "wait" (seconds before the next step), "position", "total"}.
    """
    db = get_db()
    if not ObjectId.is_valid(run_id):
        return {"done": True, "message": "Sync run not found.", "wait": 0}
    run = db.scholarship_sync_runs.find_one({"_id": ObjectId(run_id)})
    if not run:
        return {"done": True, "message": "Sync run not found.", "wait": 0}
    if run["status"] != "running":
        return {"done": True, "message": run.get("message") or "This sync has already finished.", "wait": 0}

    queue, pos = run["queue"], run["pos"]
    if pos >= len(queue):
        return _finish(run, "done", "Sync finished: " + _summary(run))
    sid = queue[pos]

    if run["tries"] >= MAX_TRIES:
        # The last tries never finished (for example the server timed out): skip it
        kind, message = "skipped", "Skipped one scholarship: its page took too long to read."
        try:
            _mark(ObjectId(sid), "Skipped: the page took too long to read")
        except Exception:
            pass
    else:
        db.scholarship_sync_runs.update_one({"_id": run["_id"]}, {"$set": {"tries": run["tries"] + 1}})
        try:
            kind, message = sync_one(sid)
        except GeminiLimitError as e:
            waits = run["limit_waits"] + 1
            db.scholarship_sync_runs.update_one(
                {"_id": run["_id"]}, {"$set": {"tries": run["tries"], "limit_waits": waits}}
            )
            if waits >= MAX_LIMIT_WAITS:
                return _finish(run, "stopped",
                               "Sync stopped: Gemini's free limit is used up for now. "
                               f"So far {_summary(run)} Click Sync again later to finish the rest.")
            return {"done": False, "message": f"{e} Waiting 60 seconds...", "wait": 60,
                    "position": pos + 1, "total": len(queue)}
        except Exception:
            current_app.logger.exception("Scholarship sync failed for %s", sid)
            kind, message = "skipped", "Skipped one scholarship because of an unexpected error."
            try:
                _mark(ObjectId(sid), "Skipped: unexpected error while syncing")
            except Exception:
                pass

    db.scholarship_sync_runs.update_one(
        {"_id": run["_id"]},
        {"$set": {"pos": pos + 1, "tries": 0, "limit_waits": 0, kind: run[kind] + 1}},
    )
    return {"done": False, "message": message, "wait": 2, "position": pos + 1, "total": len(queue)}
