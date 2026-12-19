"""One-click discovery: find scholarship pages by itself and fill the pending suggestion list.

The admin gives no links. The system:
  1. opens each official directory page in scholarship_discovery_pages.json,
  2. collects the links on it and asks Gemini which ones are pages of ONE scholarship,
  3. saves those links in the scholarship_sources collection,
  4. imports them one by one -> pending suggestions for the admin to approve.

Each call to run_step() does ONE small job, so every request stays under
Vercel's time limit. The browser keeps calling it until the run is done.
"""

import json
import os
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from bson import ObjectId

from ...auth_utils import utcnow
from ...db import get_db
from .scholarship_auto_import import (
    USER_AGENT,
    AutoImportError,
    GeminiLimitError,
    _allowed_by_robots,
    _ask_gemini,
    extract_from_text,
    fetch_page_text,
    page_fingerprint,
)
from .scholarship_suggestions_db import create_auto_suggestion, url_already_known

DIRECTORY_FILE = os.path.join(os.path.dirname(__file__), "scholarship_discovery_pages.json")
MAX_LINKS_TO_GEMINI = 250   # links from one directory page shown to Gemini
MAX_PICKS_PER_PAGE = 15     # scholarship pages taken from one directory page
MAX_IMPORTS_PER_RUN = 25    # pages read with Gemini in one run (free-tier friendly)
SKIP_FILES = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|mp4)$", re.I)
KEYWORDS = re.compile(r"scholar|award|fellow|stipend|funding|grant|bursar|stipendi", re.I)

PICK_SYSTEM = (
    "You choose links from a university or funder website. "
    "Use ONLY the links you are given. Return JSON only."
)


def load_directory_pages():
    with open(DIRECTORY_FILE, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------ 1. Collect links on a directory page

def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def collect_links(page_url: str):
    """Return [(link text, absolute url), ...] for links on the same website."""
    if not _allowed_by_robots(page_url):
        raise AutoImportError("This website does not allow automatic reading.")
    try:
        resp = requests.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=20)
    except requests.RequestException:
        raise AutoImportError("Could not open the page.")
    if resp.status_code != 200:
        raise AutoImportError(f"The website answered with error {resp.status_code}.")

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "footer"]):
        tag.decompose()

    site = _host(resp.url)
    seen, links = set(), []
    for a in soup.find_all("a", href=True):
        url = urljoin(resp.url, a["href"]).split("#")[0]
        if not url.startswith(("http://", "https://")) or _host(url) != site:
            continue
        if SKIP_FILES.search(urlparse(url).path) or url.rstrip("/") == resp.url.rstrip("/"):
            continue
        if url in seen:
            continue
        seen.add(url)
        text = re.sub(r"\s+", " ", a.get_text(" ")).strip()[:100]
        links.append((text, url))

    # Put links that look like scholarships first, then cut the list
    links.sort(key=lambda l: not (KEYWORDS.search(l[0]) or KEYWORDS.search(l[1])))
    return links[:MAX_LINKS_TO_GEMINI]


# ------------------------------------------------------------ 2. Gemini picks the scholarship pages

def pick_scholarship_links(page_url: str, links):
    if not links:
        return []
    listing = "\n".join(f"{i}. {text or '(no text)'} | {url}" for i, (text, url) in enumerate(links))
    prompt = f"""These links come from the page {page_url}.
Pick the links that open the page of ONE specific scholarship, fellowship, award or stipend
that can fund a Master's or PhD degree.
It must suit a student of a computing field (computer science, AI, data science, cybersecurity,
software engineering, networks, information systems...) or be open to all fields.
Do NOT pick: lists of many scholarships, news, events, how-to-apply guides, FAQs,
undergraduate-only awards, contact pages, pages for staff, or awards only for an unrelated field
(medicine, biology, chemistry, law, arts, journalism...) or only for one nationality other than Bangladesh.

Return JSON: {{"picks": [numbers of the chosen links]}}. Pick at most {MAX_PICKS_PER_PAGE}.

LINKS:
{listing}
"""
    raw = _ask_gemini(prompt, system=PICK_SYSTEM)
    picks = raw.get("picks") if isinstance(raw.get("picks"), list) else []
    chosen = []
    for n in picks:
        try:
            url = links[int(n)][1]  # only links that really are on the page
        except (ValueError, TypeError, IndexError):
            continue
        if url not in chosen:
            chosen.append(url)
    return chosen[:MAX_PICKS_PER_PAGE]


def _save_new_sources(urls, country, found_on):
    """Add found links to the source list. Returns how many were new."""
    db = get_db()
    added = 0
    for url in urls:
        if db.scholarship_sources.find_one({"url": url}) or url_already_known(url):
            continue
        db.scholarship_sources.insert_one({
            "url": url, "country": country, "added_by": "auto-discovery", "found_on": found_on,
            "last_result": "Not imported yet", "last_run_at": None, "created_at": utcnow(),
        })
        added += 1
    return added


# ------------------------------------------------------------ 3. Import one found link

def _save_result(source_id, text):
    get_db().scholarship_sources.update_one(
        {"_id": ObjectId(source_id)}, {"$set": {"last_result": text, "last_run_at": utcnow()}}
    )


def import_source(source_id: str) -> tuple[str, str]:
    """Import ONE found link as a pending suggestion. Returns (category, message)."""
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
    except GeminiLimitError as e:
        return "limit", str(e)  # leave it "Not imported yet" so it is tried again
    except AutoImportError as e:
        _save_result(source_id, f"Failed: {e}")
        return "error", str(e)

    if problems:
        _save_result(source_id, "Skipped: " + " ".join(problems))
        return "warning", "Skipped: " + " ".join(problems)

    create_auto_suggestion(data, evidence, page_fingerprint(text))
    _save_result(source_id, f"Added for review: {data['title']}")
    return "success", f"Added '{data['title']}' to pending suggestions."


# ------------------------------------------------------------ 4. A run = many small steps

def _next_source_to_import(last_country: str):
    """Oldest link never imported, taking countries in turn (USA, Canada, Australia, Germany...)."""
    waiting = list(get_db().scholarship_sources.find({"last_run_at": None}).sort("created_at", 1))
    if not waiting:
        return None
    countries = [p["country"] for p in load_directory_pages()]
    order = list(dict.fromkeys(countries + [w.get("country", "") for w in waiting]))
    start = order.index(last_country) + 1 if last_country in order else 0
    for country in order[start:] + order[:start]:
        for w in waiting:
            if w.get("country", "") == country:
                return w
    return waiting[0]


def start_run(admin_email: str) -> str:
    res = get_db().scholarship_discovery_runs.insert_one({
        "started_by": admin_email, "started_at": utcnow(), "status": "running",
        "scanned_pages": [], "links_found": 0, "imported": 0, "suggested": 0,
    })
    return str(res.inserted_id)


def run_step(run_id: str) -> dict:
    """Do ONE job and report it.

    Returns {"done": bool, "message": str, "wait": seconds to pause before the next step}.
    """
    db = get_db()
    run = db.scholarship_discovery_runs.find_one({"_id": ObjectId(run_id)})
    if not run:
        return {"done": True, "message": "Run not found.", "wait": 0}
    if run["status"] != "running":
        return {"done": True, "message": "This run has already finished.", "wait": 0}

    # Job A: scan the next directory page that this run has not scanned yet
    for page in load_directory_pages():
        if page["url"] in run["scanned_pages"]:
            continue
        try:
            urls = pick_scholarship_links(page["url"], collect_links(page["url"]))
        except GeminiLimitError as e:
            return {"done": False, "message": str(e), "wait": 60}  # same page again after waiting
        except AutoImportError as e:
            urls, note = [], f"could not read it ({e})"
        else:
            note = None
        added = _save_new_sources(urls, page["country"], page["url"])
        db.scholarship_discovery_runs.update_one(
            {"_id": run["_id"]},
            {"$set": {"scanned_pages": run["scanned_pages"] + [page["url"]],
                      "links_found": run["links_found"] + added}},
        )
        site = _host(page["url"])
        if note:
            return {"done": False, "message": f"{page['country']} - {site}: {note}", "wait": 1}
        return {"done": False, "wait": 3,
                "message": f"{page['country']} - {site}: {len(urls)} scholarship pages, {added} new"}

    # Job B: import the next link that was never imported
    if run["imported"] < MAX_IMPORTS_PER_RUN:
        src = _next_source_to_import(run.get("last_country", ""))
        if src:
            category, message = import_source(str(src["_id"]))
            if category == "limit":
                return {"done": False, "message": message, "wait": 60}
            db.scholarship_discovery_runs.update_one(
                {"_id": run["_id"]},
                {"$set": {"imported": run["imported"] + 1, "last_country": src.get("country", ""),
                          "suggested": run["suggested"] + (1 if category == "success" else 0)}},
            )
            return {"done": False, "message": message, "wait": 3}

    # Nothing left: finish the run
    db.scholarship_discovery_runs.update_one(
        {"_id": run["_id"]}, {"$set": {"status": "done", "finished_at": utcnow()}}
    )
    left = db.scholarship_sources.count_documents({"last_run_at": None})
    message = (f"Finished. Found {run['links_found']} new links, read {run['imported']} pages, "
               f"added {run['suggested']} to pending suggestions.")
    if left:
        message += f" {left} links are still waiting: click the button again later to continue."
    return {"done": True, "message": message, "wait": 0}
