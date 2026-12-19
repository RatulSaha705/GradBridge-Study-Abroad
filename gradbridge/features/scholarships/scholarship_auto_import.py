"""Auto-import: read an official scholarship web page and turn it into catalog fields.

Flow: download page -> plain text -> Gemini fills a JSON form -> Python checks every value.
This file never saves anything. The caller decides what to do with the result
(pre-fill the admin form, or create a pending suggestion).
"""

import hashlib
import json
import re
from datetime import date
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from flask import current_app

from .scholarship_constants import (
    APPROVED_DESTINATIONS,
    APPROVED_DEGREE_LEVELS,
    APPROVED_IT_SUBJECTS,
    FUNDING_OPTIONS,
)

USER_AGENT = "GradBridgeBot/1.0 (university student project; scholarship catalog)"
GENERATE_CONTENT_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MAX_PAGE_CHARS = 15000  # keep the prompt small for the free tier
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class AutoImportError(RuntimeError):
    """A problem with a simple message that is safe to show to the admin."""


class GeminiLimitError(AutoImportError):
    """Gemini's free-tier limit was hit. Wait and try the same item again."""


# ---------------------------------------------------------------- 1. Download the page

def _allowed_by_robots(url: str) -> bool:
    """Respect the website's robots.txt rules."""
    parts = urlparse(url)
    try:
        r = requests.get(
            f"{parts.scheme}://{parts.netloc}/robots.txt",
            headers={"User-Agent": USER_AGENT},
            timeout=10,
        )
    except requests.RequestException:
        return True
    if r.status_code != 200:
        return True  # no robots.txt means no rules
    rp = RobotFileParser()
    rp.parse(r.text.splitlines())
    return rp.can_fetch(USER_AGENT, url)


def fetch_page_text(url: str) -> str:
    """Download a web page and return only its readable text."""
    if not url.startswith(("http://", "https://")):
        raise AutoImportError("Please enter a full link that starts with https://")
    if not _allowed_by_robots(url):
        raise AutoImportError("This website does not allow automatic reading. Please fill the form by hand.")
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    except requests.RequestException:
        raise AutoImportError("Could not open the page. Check the link and your internet connection.")
    if resp.status_code != 200:
        raise AutoImportError(f"The website answered with error {resp.status_code}.")
    if "html" not in resp.headers.get("Content-Type", ""):
        raise AutoImportError("This link is not a normal web page (maybe a PDF). Please fill the form by hand.")

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "form", "svg"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    if len(text) < 200:
        raise AutoImportError("The page has almost no text (it may need JavaScript). Please fill the form by hand.")
    return text[:MAX_PAGE_CHARS]


def page_fingerprint(text: str) -> str:
    """A short code that changes whenever the page text changes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 2. Ask Gemini to fill the form

SYSTEM_INSTRUCTION = (
    "You copy facts from an official scholarship web page into JSON. "
    "Use ONLY what the page text says. Never guess and never use outside knowledge. "
    'If a fact is not clearly written on the page, use the exact string "Unknown". '
    "Return JSON only, with no other text."
)


def _build_prompt(page_text: str, url: str) -> str:
    return f"""Read this scholarship page and return ONE JSON object with these keys:

- "is_single_scholarship": true if the page is about ONE specific scholarship, false if it is a list of many or not a scholarship.
- "title": the scholarship's official name.
- "destination": one of {APPROVED_DESTINATIONS} (the country where the student will study), or "Unknown".
- "institution": the university or funding organisation.
- "intake": for example "Fall 2027" or "Winter 2027/28", or "Unknown".
- "degree_level": one of {APPROVED_DEGREE_LEVELS}, or "Unknown". Use "Master's & PhD" only if both are clearly allowed.
- "subject_tags": a list chosen ONLY from {APPROVED_IT_SUBJECTS}. If the scholarship is open to all fields of study, return ["ALL"]. If no computing/IT field is eligible, return [].
- "funding_coverage": one of {FUNDING_OPTIONS}.
- "nationality_restrictions": a short phrase from the page about who may apply, or "Unknown".
- "bangladesh_eligible": "yes" if Bangladeshi citizens can clearly apply, "no" if they clearly cannot, otherwise "unknown".
- "deadline": the next application deadline as YYYY-MM-DD, or "Unknown". Never guess the year.
- "deadline_timezone": an IANA timezone such as "Europe/Berlin" only if the page states the time zone, otherwise "Unknown".
- "evidence": an object with a short quote (at most 20 words) copied from the page for each of: title, deadline, funding_coverage, degree_level, nationality_restrictions. Use "" if there is no quote.

PAGE URL: {url}
PAGE TEXT:
{page_text}
"""


def _response_text(data: dict) -> str:
    """Get the model's text from either Gemini response format."""
    for cand in data.get("candidates") or []:
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        if text.strip():
            return text
    parts = []
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            parts += [c.get("text", "") for c in step.get("content") or [] if c.get("type") == "text"]
    if not parts:
        parts = [o.get("text", "") for o in data.get("outputs") or [] if o.get("type") == "text"]
    return "".join(parts)


def _ask_gemini(prompt: str, system: str = SYSTEM_INSTRUCTION) -> dict:
    api_key = (current_app.config.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise AutoImportError("GEMINI_API_KEY is missing in the .env file.")
    model = (current_app.config.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    try:
        resp = requests.post(
            GENERATE_CONTENT_URL.format(model=model),
            headers=headers,
            json={
                "system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0,
                    "maxOutputTokens": 4096,
                    "responseMimeType": "application/json",
                },
            },
            timeout=90,
        )
        if resp.status_code == 404:  # some models only work on the Interactions API
            resp = requests.post(
                INTERACTIONS_URL,
                headers=headers,
                json={
                    "model": model,
                    "system_instruction": system,
                    "input": prompt,
                    "store": False,
                    "generation_config": {"max_output_tokens": 4096},
                },
                timeout=90,
            )
    except requests.RequestException:
        raise AutoImportError("Could not reach Gemini. Try again in a minute.")

    if resp.status_code == 429:
        raise GeminiLimitError("Gemini free-tier limit reached. Wait a minute and try again.")
    if resp.status_code in (500, 503):
        raise GeminiLimitError("Gemini is busy right now. Wait a minute and try again.")
    if resp.status_code != 200:
        raise AutoImportError(f"Gemini returned error {resp.status_code}. Check GEMINI_API_KEY and GEMINI_MODEL.")

    raw = _response_text(resp.json())
    match = re.search(r"\{.*\}", raw, re.S)  # take the JSON part even if wrapped in ```json
    if not match:
        raise AutoImportError("Gemini did not return usable data. Please try again.")
    try:
        return json.loads(match.group(0))
    except ValueError:
        raise AutoImportError("Gemini returned broken data. Please try again.")


# ---------------------------------------------------------------- 3. Check every value in Python

def _text(value) -> str:
    value = str(value or "").strip()
    return value if value and value.lower() != "unknown" else "Unknown"


def clean_extracted(raw: dict, url: str, country_hint: str = ""):
    """Return (data, evidence, problems).

    data     -> dict with the same keys as the admin scholarship form
    evidence -> quotes from the page, for the admin to check
    problems -> reasons this record is out of scope (empty list = OK to import)
    """
    problems = []

    if raw.get("is_single_scholarship") is False:
        problems.append("The page is a list or is not about one specific scholarship.")

    title = str(raw.get("title") or "").strip()
    if not title or title.lower() == "unknown":
        problems.append("No scholarship title was found.")
        title = ""

    destination = _text(raw.get("destination"))
    if destination == "Unknown" and country_hint in APPROVED_DESTINATIONS:
        destination = country_hint  # the country you wrote in the source list
    if destination not in APPROVED_DESTINATIONS:
        problems.append("Destination is not USA, Canada, Australia or Germany.")

    degree_level = _text(raw.get("degree_level"))
    if degree_level not in APPROVED_DEGREE_LEVELS:
        problems.append("The page does not say Master's or PhD.")

    tags = raw.get("subject_tags") if isinstance(raw.get("subject_tags"), list) else []
    if "ALL" in tags:
        tags = list(APPROVED_IT_SUBJECTS)
    tags = [t for t in tags if t in APPROVED_IT_SUBJECTS]
    if not tags:
        problems.append("None of our approved IT subjects is eligible.")

    if str(raw.get("bangladesh_eligible", "")).strip().lower() == "no":
        problems.append("Bangladeshi students are not eligible.")

    funding = _text(raw.get("funding_coverage"))
    if funding not in FUNDING_OPTIONS:
        funding = "Unknown"

    deadline = _text(raw.get("deadline"))
    if DATE_RE.match(deadline):
        try:
            date.fromisoformat(deadline)
        except ValueError:
            deadline = "Unknown"
    else:
        deadline = "Unknown"

    data = {
        "title": title,
        "destination": destination,
        "institution": _text(raw.get("institution")),
        "intake": _text(raw.get("intake")),
        "degree_level": degree_level,
        "subject_tags": tags,
        "funding_coverage": funding,
        "nationality_restrictions": _text(raw.get("nationality_restrictions")),
        "deadline": deadline,
        "deadline_timezone": _text(raw.get("deadline_timezone")),
        "official_url": url,
        "last_verification_date": date.today().isoformat(),
        "notes": "",
    }
    evidence = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
    return data, evidence, problems


# ---------------------------------------------------------------- 4. One function that does it all

def extract_from_text(page_text: str, url: str, country_hint: str = ""):
    raw = _ask_gemini(_build_prompt(page_text, url))
    return clean_extracted(raw, url, country_hint)


def import_from_url(url: str, country_hint: str = ""):
    """Download + extract + check. Returns (data, evidence, problems, page_hash)."""
    url = (url or "").strip()
    text = fetch_page_text(url)
    data, evidence, problems = extract_from_text(text, url, country_hint)
    return data, evidence, problems, page_fingerprint(text)