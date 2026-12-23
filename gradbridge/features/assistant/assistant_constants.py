import re

DAILY_REQUEST_LIMIT = 20

LANGUAGES = {
    "en": {"label": "English", "short": "English"},
    "bn": {"label": "বাংলা (Bangla)", "short": "বাংলা"},
}

# Shown as clickable suggestion chips (users can also type any free-form question)
SUGGESTED_QUESTIONS = [
     {
        "key": "profile_match",
        "label": "Suggest for my profile",
        "faq_category": "general",
        "en_prompt": "Suggest scholarships, programs and RA posts that match my profile.",
        "bn_prompt": "আমার প্রোফাইল অনুযায়ী স্কলারশিপ, প্রোগ্রাম ও RA পোস্ট সাজেস্ট করো।",
    },
    {
        "key": "discover",
        "label": "Best options for CS / AI",
        "faq_category": "general",
        "en_prompt": "Which scholarships, programs, or professors with RA roles are available for Computer Science or AI?",
        "bn_prompt": "কম্পিউটার সায়েন্স বা এআই-এর জন্য কোন কোন স্কলারশিপ, প্রোগ্রাম এবং প্রফেসরের RA পদ আছে?",
    },
    {
        "key": "professors_ra",
        "label": "Professors & RA roles",
        "faq_category": "general",
        "en_prompt": "Which professors have open RA/TA positions or active research grants?",
        "bn_prompt": "কোন কোন প্রফেসরের বর্তমানে RA/TA পদ বা রিসার্চ গ্রান্ট চালু আছে?",
    },
    {
        "key": "deadlines",
        "label": "Deadlines & dates",
        "faq_category": "deadlines",
        "en_prompt": "What are the application deadlines, intake, and key dates?",
        "bn_prompt": "আবেদনের শেষ তারিখ, ইনটেক ও গুরুত্বপূর্ণ সময়সূচি কী?",
    },
    {
        "key": "eligibility",
        "label": "Eligibility & requirements",
        "faq_category": "eligibility",
        "en_prompt": "What are the eligibility criteria, GPA, IELTS, and GRE requirements?",
        "bn_prompt": "যোগ্যতা, সিজিপিএ, IELTS ও GRE শর্তগুলো কী কী?",
    },
    {
        "key": "funding",
        "label": "Funding coverage",
        "faq_category": "funding",
        "en_prompt": "What funding coverage, tuition details, or stipend information is published?",
        "bn_prompt": "টিউশন ফি, মাসিক ভাতা বা ফান্ডিং কভারেজ সম্পর্কে প্রকাশিত তথ্য কী?",
    },
    {
        "key": "steps",
        "label": "Application steps",
        "faq_category": "steps",
        "en_prompt": "What are the published application steps and official portal instructions?",
        "bn_prompt": "আবেদনের ধাপগুলো এবং অফিসিয়াল পোর্টালের নির্দেশনা কী?",
    },
    {
        "key": "documents",
        "label": "Documents needed",
        "faq_category": "documents",
        "en_prompt": "What application documents are needed?",
        "bn_prompt": "আবেদনের জন্য কী কী ডকুমেন্ট প্রয়োজন?",
    },
]

QUESTION_TEMPLATES = {item["key"]: item for item in SUGGESTED_QUESTIONS}
QUESTION_TEMPLATES["open"] = {
    "key": "open",
    "label": "Open question",
    "faq_category": "general",
    "en_prompt": "",
    "bn_prompt": "",
}

INSUFFICIENT_MESSAGES = {
    "en": (
        "GradBridge's published catalog records (scholarships, programs, professors, and FAQs) "
        "do not contain enough approved information to answer this question. "
        "Please check the official source page or try a broader catalog search."
    ),
    "bn": (
        "এই প্রশ্নের উত্তর দেওয়ার মতো পর্যাপ্ত তথ্য GradBridge-এর প্রকাশিত রেকর্ডে নেই। "
        "অনুগ্রহ করে অফিসিয়াল পেজ দেখুন অথবা ক্যাটালগ সার্চ ব্যবহার করুন।"
    ),
}

PRIVACY_REFUSAL_MESSAGES = {
    "en": (
        "I can suggest scholarships, programs and RA posts that fit your saved profile, but I cannot "
        "review your SOP/LOM/CV or predict your admission chances. Try asking: "
        "Suggest scholarships that match my profile."
    ),
    "bn": (
        "আমি আপনার প্রোফাইলের সাথে মানানসই স্কলারশিপ, প্রোগ্রাম ও RA পোস্ট সাজেস্ট করতে পারি, কিন্তু "
        "SOP/LOM/CV মূল্যায়ন বা ভর্তির সম্ভাবনা অনুমান করতে পারি না।"
    ),
}

# Blocks document review and admission predictions
OUT_OF_SCOPE_PATTERNS = [
    r"\bmy\s+(sop|lom|cv|resume|chance|chances)\b",
    r"\b(will i get|can i get admitted|predict my|my admission|admit me|evaluate my|review my)\b",
    r"\b(chance of getting|chances of admission|odds of admission|acceptance chance)\b",
    r"(আমার\s*(এসওপি|সিভি|ভর্তির সম্ভাবনা|চান্স))",
    r"(আমি\s*(কি\s*)?(ভর্তি\s*হতে\s*পারব|চান্স\s*পাব))",
]

# The student is asking for help based on their own profile
PROFILE_PATTERNS = [
    r"\bmy\s+(profile|cgpa|gpa|ielts|gre|scores?|skills?|research|interests?|background|results?)\b",
    r"\b(suggest|recommend)\b.*\b(me|my)\b",
    r"\b(for|suits?|fits?|match|matches)\s+me\b",
    r"আমার\s*(জন্য|প্রোফাইল|সিজিপিএ|জিপিএ|আইইএলটিএস|জিআরই|স্কিল|রিসার্চ)",
    r"আমাকে.*(সাজেস্ট|পরামর্শ)",
]


def _matches_any(patterns: list[str], text: str) -> bool:
    low = (text or "").strip().lower()
    return any(re.search(pattern, low) for pattern in patterns)


def is_private_or_prediction_question(text: str) -> bool:
    return _matches_any(OUT_OF_SCOPE_PATTERNS, text)


def is_profile_question(text: str) -> bool:
    return _matches_any(PROFILE_PATTERNS, text)


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())