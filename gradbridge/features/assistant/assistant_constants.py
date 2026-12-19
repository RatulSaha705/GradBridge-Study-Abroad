import re

DAILY_REQUEST_LIMIT = 20

LANGUAGES = {
    "en": {"label": "English", "short": "English"},
    "bn": {"label": "বাংলা (Bangla)", "short": "বাংলা"},
}

QUESTION_TEMPLATES = {
    "deadlines": {
        "label": "Deadlines & key dates",
        "faq_category": "deadlines",
        "en_prompt": "What are the application deadlines, intake, and key dates for this record?",
        "bn_prompt": "এই স্কলারশিপ বা প্রোগ্রামের আবেদনের শেষ তারিখ, ইনটেক ও গুরুত্বপূর্ণ সময়সূচি কী?",
    },
    "eligibility": {
        "label": "Eligibility & requirements",
        "faq_category": "eligibility",
        "en_prompt": "What are the eligibility criteria, degree, GPA, language, and test requirements?",
        "bn_prompt": "এই প্রোগ্রাম বা স্কলারশিপের যোগ্যতা, ডিগ্রি, সিজিপিএ ও ভাষাগত শর্তগুলো কী কী?",
    },
    "funding": {
        "label": "Funding coverage",
        "faq_category": "funding",
        "en_prompt": "What funding coverage, tuition details, or stipend information is published?",
        "bn_prompt": "এতে টিউশন ফি, মাসিক ভাতা বা ফান্ডিং কভারেজ সম্পর্কে প্রকাশিত তথ্য কী?",
    },
    "steps": {
        "label": "Application steps",
        "faq_category": "steps",
        "en_prompt": "What are the published application steps and official portal instructions?",
        "bn_prompt": "আবেদনের ধাপগুলো এবং অফিসিয়াল পোর্টালের নির্দেশনা কী?",
    },
    "documents": {
        "label": "Documents needed",
        "faq_category": "documents",
        "en_prompt": "What application documents and verifications are mentioned in the published records?",
        "bn_prompt": "প্রকাশিত রেকর্ড অনুযায়ী আবেদনের জন্য কী কী ডকুমেন্ট প্রয়োজন?",
    },
}

INSUFFICIENT_MESSAGES = {
    "en": (
        "GradBridge's published catalog records and FAQs do not contain enough approved "
        "information to answer this question. Please check the official source page directly."
    ),
    "bn": (
        "এই প্রশ্নের উত্তর দেওয়ার মতো পর্যাপ্ত তথ্য GradBridge-এর প্রকাশিত রেকর্ডে নেই। "
        "অনুগ্রহ করে অফিসিয়াল পেজ দেখুন।"
    ),
}

PRIVACY_REFUSAL_MESSAGES = {
    "en": (
        "This assistant only explains approved public catalog records and FAQs. "
        "It cannot read your private profile, review your documents, or predict your admission chances."
    ),
    "bn": (
        "এই অ্যাসিস্ট্যান্ট শুধুমাত্র GradBridge-এর প্রকাশিত পাবলিক ক্যাটালগ ও FAQ থেকে উত্তর দেয়। "
        "এটি আপনার ব্যক্তিগত প্রোফাইল, ডকুমেন্ট মূল্যায়ন বা ভর্তির সম্ভাবনা অনুমান করতে পারে না।"
    ),
}

# Patterns that indicate the user is asking for private profile evaluation,
# document review, or admission probability predictions (strictly out of scope).
OUT_OF_SCOPE_PATTERNS = [
    r"\bmy\s+(cgpa|gpa|ielts|gre|toefl|profile|sop|lom|cv|resume|chance|chances|score|scores)\b",
    r"\b(will i get|can i get|am i eligible|do i qualify|predict my|my admission|admit me|evaluate my|review my)\b",
    r"\b(chance of getting|chances of admission|odds of admission|acceptance chance)\b",
    r"(আমার\s*(সিজিপিএ|জিপিএ|প্রোফাইল|আইইএলটিএস|জিআরই|এসওপি|সিভি|ভর্তি|চান্স|সম্ভাবনা))",
    r"(আমি\s*(কি\s*)?(চান্স|ভর্তি|যোগ্য|পাবো|পাব))",
]


def is_private_or_prediction_question(text: str) -> bool:
    low = (text or "").strip().lower()
    if not low:
        return False
    return any(re.search(pat, low, re.IGNORECASE) for pat in OUT_OF_SCOPE_PATTERNS)


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())