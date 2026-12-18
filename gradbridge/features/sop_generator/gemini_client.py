"""Small client for the Google Gemini Interactions API (uses `requests`, no extra package).

Docs: https://ai.google.dev/api/interactions-api
"""

import time

import requests
from flask import current_app

from .sop_constants import DOC_TYPES, TONES

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_MODEL = "gemini-4-hydrogen"


class GeminiError(RuntimeError):
    """Raised with a message that is safe to show to the student."""


SYSTEM_INSTRUCTION = (
    "You are an admissions-writing assistant for Bangladeshi students applying to "
    "funded master's and PhD programmes abroad. Write honest, specific, well-structured "
    "application documents in clear English. Use ONLY the facts given in the student data. "
    "Never invent grades, test scores, publications, awards, employers or experiences. "
    "If something important is missing, write a short placeholder in square brackets, "
    "for example [add your final-year project result here]. Return only the document "
    "text, with no commentary before or after it and no Markdown formatting symbols."
)


def _line(label, value):
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value if str(v).strip())
    value = (str(value) if value is not None else "").strip()
    return f"- {label}: {value}" if value else None


def build_prompt(doc_type: str, user: dict, scholarship: dict | None, inputs: dict) -> str:
    """Turn the student's profile, the chosen scholarship and the form inputs into a prompt."""
    spec = DOC_TYPES[doc_type]
    p = user.get("profile") or {}

    student_lines = [
        _line("Name", user.get("name")),
        _line("Current / completed degree", p.get("degree_level")),
        _line("CGPA", p.get("cgpa")),
        _line("Completed courses", p.get("completed_courses")),
        _line("Research interests", p.get("research_interests")),
        _line("Skills", p.get("skills")),
        _line("IELTS score", p.get("ielts_score")),
        _line("GRE score", p.get("gre_score")),
        "- Home country: Bangladesh",
    ]

    if scholarship:
        sch_lines = [
            _line("Scholarship", scholarship.get("title")),
            _line("Institution / funder", scholarship.get("institution")),
            _line("Destination", scholarship.get("destination")),
            _line("Degree level", scholarship.get("degree_level")),
            _line("Subject areas", scholarship.get("subject_tags")),
            _line("Funding coverage", scholarship.get("funding_coverage")),
        ]
    else:
        sch_lines = ["- No specific scholarship chosen: keep the document general but tailored to the field."]

    form_lines = [
        _line("Target programme / field", inputs.get("target_program")),
        _line("Career goals", inputs.get("career_goals")),
        _line("Key achievements and projects", inputs.get("achievements")),
        _line("Anything else to include", inputs.get("notes")),
    ]

    parts = [
        f"Write the student's {spec['label']} ({spec['words']}).",
        spec["guide"],
        f"Tone: {TONES.get(inputs.get('tone'), TONES['formal'])}.",
        "",
        "STUDENT DATA",
        *[l for l in student_lines if l],
        "",
        "TARGET SCHOLARSHIP",
        *[l for l in sch_lines if l],
        "",
        "STUDENT'S OWN NOTES",
        *([l for l in form_lines if l] or ["- (none given)"]),
    ]
    return "\n".join(parts)


def build_revision_prompt(doc_type: str, current_text: str, instruction: str) -> str:
    spec = DOC_TYPES[doc_type]
    return (
        f"Here is the current draft of a student's {spec['label']}. "
        f"Revise it following this instruction: {instruction.strip()}\n"
        "Keep every fact the same; do not add new achievements, scores or experiences. "
        "Return the full revised document only.\n\n"
        "CURRENT DRAFT\n"
        f"{current_text}"
    )


def generate_text(prompt: str) -> str:
    """Send one prompt to Gemini and return the generated text, or raise GeminiError."""
    api_key = (current_app.config.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise GeminiError(
            "The AI writer is not set up yet: GEMINI_API_KEY is missing in the .env file."
        )
    model = (current_app.config.get("GEMINI_MODEL") or DEFAULT_MODEL).strip()

    body = {
        "model": model,
        "system_instruction": SYSTEM_INSTRUCTION,
        "input": prompt,
        # Do not keep the student's profile text on Google's side after answering.
        "store": False,
        "generation_config": {"max_output_tokens": 8192},
    }

    # Google's servers sometimes fail briefly (500/503 "overloaded"): retry twice, waiting 2 s then 4 s.
    for attempt in range(3):
        try:
            resp = requests.post(
                GEMINI_URL,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=body,
                timeout=90,
            )
        except requests.Timeout:
            raise GeminiError("The AI writer took too long to answer. Please try again.")
        except requests.RequestException:
            raise GeminiError("Could not reach the AI writer. Check your internet connection and try again.")
        if resp.status_code < 500:
            break
        current_app.logger.warning(
            "Gemini server error (%s), attempt %s of 3: %s", resp.status_code, attempt + 1, _error_detail(resp)
        )
        if attempt < 2:
            time.sleep(2 * (attempt + 1))

    if resp.status_code == 429:
        raise GeminiError("The AI writer is busy (rate limit reached). Please wait a minute and try again.")
    if resp.status_code in (400, 401, 403, 404):
        detail = _error_detail(resp)
        current_app.logger.warning("Gemini rejected the request (%s): %s", resp.status_code, detail)
        low = detail.lower()
        if "billing" in low or "free tier" in low:
            raise GeminiError(
                "Your Gemini project cannot use the free tier for this model. Try another model in "
                "GEMINI_MODEL (for example gemini-4-hydrogen), or set up billing in Google AI Studio."
            )
        if "model" in low and any(s in low for s in ("not found", "not supported", "invalid", "no longer available")):
            raise GeminiError(f"The AI model '{model}' is not available for your key. Change GEMINI_MODEL in the .env file.")
        if "api key" in low or "api_key" in low or resp.status_code == 401:
            raise GeminiError("Google did not accept the GEMINI_API_KEY. Copy the key again from Google AI Studio.")
        if "location" in low and "not supported" in low:
            raise GeminiError("The Gemini API is not available from your current location or network.")
        raise GeminiError("The AI writer rejected the request. Check that GEMINI_API_KEY and GEMINI_MODEL are correct.")
    if resp.status_code >= 500:
        if resp.status_code == 503:
            raise GeminiError("Google's AI service is overloaded right now. Please wait a minute and try again.")
        raise GeminiError("The AI writer had a temporary problem on Google's side. Please try again in a minute.")
    if resp.status_code != 200:
        raise GeminiError(f"The AI writer returned an unexpected error ({resp.status_code}).")

    data = resp.json()
    if str(data.get("status", "")).lower() in ("failed", "cancelled"):
        raise GeminiError("The AI writer could not finish this draft. Please try again.")

    text = _extract_text(data)
    if not text:
        raise GeminiError("The AI writer returned an empty answer. Try rewording your notes and try again.")
    return text


def _error_detail(resp) -> str:
    """Google's error message from a failed response (never contains the API key)."""
    try:
        err = resp.json().get("error", {})
        return f"{err.get('status', '')} {err.get('message', '')}".strip()
    except ValueError:
        return (resp.text or "")[:300]


def _extract_text(data: dict) -> str:
    """Pull the model's text out of an Interactions API response.

    Current schema: steps[] -> {type: "model_output", content: [{type: "text", text}]}
    Older schema:   outputs[] -> {type: "text", text}
    """
    parts = []
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            parts += [c.get("text", "") for c in step.get("content") or [] if c.get("type") == "text"]
    if not parts:
        parts = [o.get("text", "") for o in data.get("outputs") or [] if o.get("type") == "text"]
    if not parts and isinstance(data.get("output_text"), str):
        parts = [data["output_text"]]
    return "".join(parts).strip()
