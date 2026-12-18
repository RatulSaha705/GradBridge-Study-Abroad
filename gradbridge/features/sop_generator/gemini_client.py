"""Small client for the Google Gemini REST API (uses `requests`, no extra package).

Docs: https://ai.google.dev/api/generate-content
"""

import requests
from flask import current_app

from .sop_constants import DOC_TYPES, TONES

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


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
    model = (current_app.config.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()

    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 4096,
            # Skip hidden "thinking" so the whole token budget goes to the document.
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }

    try:
        resp = requests.post(
            GEMINI_URL.format(model=model),
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=60,
        )
    except requests.Timeout:
        raise GeminiError("The AI writer took too long to answer. Please try again.")
    except requests.RequestException:
        raise GeminiError("Could not reach the AI writer. Check your internet connection and try again.")

    if resp.status_code == 429:
        raise GeminiError("The AI writer is busy (rate limit reached). Please wait a minute and try again.")
    if resp.status_code in (400, 401, 403):
        try:
            detail = resp.json().get("error", {}).get("message", "")
        except ValueError:
            detail = ""
        current_app.logger.warning("Gemini rejected the request (%s): %s", resp.status_code, detail)
        raise GeminiError("The AI writer rejected the request. Check that GEMINI_API_KEY and GEMINI_MODEL are correct.")
    if resp.status_code >= 500:
        raise GeminiError("The AI writer had a temporary problem. Please try again.")
    if resp.status_code != 200:
        raise GeminiError(f"The AI writer returned an unexpected error ({resp.status_code}).")

    data = resp.json()
    if data.get("promptFeedback", {}).get("blockReason"):
        raise GeminiError("The AI writer refused this request. Try rewording your notes.")

    candidates = data.get("candidates") or []
    if not candidates:
        raise GeminiError("The AI writer returned no text. Please try again.")
    cand = candidates[0]
    text = "".join(part.get("text", "") for part in (cand.get("content") or {}).get("parts", [])).strip()
    if not text:
        if cand.get("finishReason") == "SAFETY":
            raise GeminiError("The AI writer stopped for safety reasons. Try rewording your notes.")
        raise GeminiError("The AI writer returned an empty answer. Please try again.")
    return text
