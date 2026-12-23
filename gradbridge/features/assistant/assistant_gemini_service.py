"""
Gemini Developer API client for the Scholarship Information Assistant.
Sends approved public catalog records (scholarships, programs, professors/RA labs, RA posts)
+ FAQ passages + the question. Study details from the student's profile are added only when the
student asks for personal suggestions. Never sends the name, email or review documents.
"""

import time
import requests
from flask import current_app
from .assistant_constants import INSUFFICIENT_MESSAGES

GENERATE_CONTENT_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_MODEL = "gemini-2.5-flash"


class AssistantGeminiError(RuntimeError):
    """Safe user-facing error raised when the Gemini API cannot answer."""


def _build_system_instruction(language: str, is_discovery: bool = False, has_profile: bool = False) -> str:
    lang_rule = (
        "Write the answer in clear, natural Bangla (বাংলা)."
        if language == "bn"
        else "Write the answer in clear, concise English."
    )

    if has_profile and is_discovery:
        mode_rule = (
            "Suggest up to 5 records that fit the STUDENT PROFILE best, best match first, as short bullet "
            "points with [SOURCE N] citations. Suggest only the type the student asked for "
            "(scholarship, program or RA post)."
        )
    elif is_discovery:
        mode_rule = (
            "The student has not selected a single record yet and is exploring options across GradBridge's "
            "public catalog. Compare and present the most relevant scholarships, programs, and professors/RA "
            "roles from the provided records as short bullet points with [SOURCE N] citations, and mention "
            "that they can click 'Focus' on any option below to ask detailed follow-up questions."
        )
    else:
        mode_rule = (
            "Answer the student's question clearly and concisely (3–6 sentences or short bullet points) "
            "about the selected record, citing [SOURCE N]."
        )

    if has_profile:
        profile_rule = (
            "The student asked for personal help, so a STUDENT PROFILE is included. Use it only to choose and "
            "explain records. Say in one sentence why each record fits, and name any published requirement "
            "the profile does not meet or does not show. "
        )
    else:
        profile_rule = "Never evaluate a student's private profile. "

    return (
        "You are GradBridge's public study-abroad catalog assistant for Bangladeshi students. "
        "You MUST obey these strict rules:\n"
        "1. Take every fact about a scholarship, program or RA post ONLY from the APPROVED PUBLIC CATALOG RECORDS and FAQs provided below.\n"
        "2. Do NOT use outside knowledge, do NOT invent deadlines, funding amounts, RA positions, or URLs.\n"
        f"3. {profile_rule}Never review documents or predict admission chances. "
        "If the student asks for that, or if the provided records do not contain enough information to answer, "
        "reply with the single exact token: INSUFFICIENT_INFORMATION\n"
        f"4. {mode_rule}\n"
        f"5. {lang_rule}\n"
        "6. Do not use Markdown headings (#) or code blocks."
    )


def _call_generate_content(api_key: str, model: str, system_inst: str, prompt: str) -> requests.Response:
    url = GENERATE_CONTENT_URL.format(model=model)
    body = {
        "system_instruction": {"parts": [{"text": system_inst}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.15,
            "maxOutputTokens": 900,
        },
    }
    return requests.post(
        url,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=body,
        timeout=30,
    )


def _call_interactions(api_key: str, model: str, system_inst: str, prompt: str) -> requests.Response:
    body = {
        "model": model,
        "system_instruction": system_inst,
        "input": prompt,
        "store": False,
        "generation_config": {"max_output_tokens": 900},
    }
    return requests.post(
        INTERACTIONS_URL,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=body,
        timeout=30,
    )


def _extract_text_from_response(data: dict) -> str:
    candidates = data.get("candidates") or []
    if candidates:
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if text:
            return text

    parts = []
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            parts += [c.get("text", "") for c in step.get("content") or [] if c.get("type") == "text"]
    if not parts:
        parts = [o.get("text", "") for o in data.get("outputs") or [] if o.get("type") == "text"]
    if not parts and isinstance(data.get("output_text"), str):
        parts = [data["output_text"]]
    return "".join(parts).strip()


def ask_gemini_from_catalog(
    context_text: str,
    template_label: str,
    generic_question: str,
    language: str = "en",
    is_discovery: bool = False,
    profile_text: str = "",
) -> tuple[str, bool]:
    """
    Send approved public catalog text + the question to Gemini.
    profile_text is filled only when the student asked for personal suggestions.
    Returns (answer_text, is_insufficient).
    """
    api_key = (current_app.config.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise AssistantGeminiError("GEMINI_API_KEY is not configured in .env.")

    model = (current_app.config.get("GEMINI_MODEL") or DEFAULT_MODEL).strip()
    system_inst = _build_system_instruction(language, is_discovery=is_discovery, has_profile=bool(profile_text))
    profile_block = f"STUDENT PROFILE:\n{profile_text}\n\n" if profile_text else ""
    prompt = (
        f"MODE: {'Catalog Discovery (multiple options)' if is_discovery else 'Focused Record Inquiry'}\n"
        f"TOPIC HINT: {template_label}\n"
        f"QUESTION: {generic_question.strip()}\n\n"
        f"{profile_block}"
        "APPROVED PUBLIC CATALOG RECORDS & FAQS:\n"
        f"{context_text}\n"
    )

    resp = None
    for attempt in range(2):
        try:
            resp = _call_generate_content(api_key, model, system_inst, prompt)
            if resp.status_code == 404:
                resp = _call_interactions(api_key, model, system_inst, prompt)
        except requests.Timeout:
            raise AssistantGeminiError("Gemini timed out. Showing catalog search results instead.")
        except requests.RequestException:
            raise AssistantGeminiError("Could not reach Gemini API. Showing catalog search results instead.")

        if resp.status_code < 500:
            break
        if attempt == 0:
            time.sleep(1.5)

    if resp.status_code == 429:
        raise AssistantGeminiError("Free-tier Gemini rate limit reached. Showing catalog search results instead.")
    if resp.status_code != 200:
        raise AssistantGeminiError(f"Gemini API returned status {resp.status_code}. Showing catalog search results instead.")

    raw_text = _extract_text_from_response(resp.json())
    if not raw_text or "INSUFFICIENT_INFORMATION" in raw_text.upper():
        return INSUFFICIENT_MESSAGES.get(language, INSUFFICIENT_MESSAGES["en"]), True

    return raw_text, False