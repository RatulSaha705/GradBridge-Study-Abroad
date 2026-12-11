"""Pure rule engine for the Rule-Based Requirement Checker.

No Flask, no database: it takes plain dicts (a student profile and annotated
program records) and returns plain dicts, so it is easy to test and reuse.

Order of work, as the spec requires:
  1. HARD requirements are evaluated for every program.
  2. PREFERENCE ranking is applied only to programs with no failed hard rule.
Scores are preference matches, never admission probabilities.
"""
import hashlib
import json
import re
from datetime import date, datetime, timedelta

from .checker_constants import (
    ENGINE_VERSION, MEETS, NOT_MET, CONFIRM,
    OVERALL_ALL_MET, OVERALL_CONFIRM, OVERALL_UNMET,
    PREF_WEIGHTS, PROFILE_FIELDS, RULE_FIELDS, EXPLAIN,
)


# ----------------------------------------------------------------------------
# Parsing helpers (profile values are free text / strings)
# ----------------------------------------------------------------------------
def _first_number(value):
    match = re.search(r"\d+(?:\.\d+)?", str(value if value is not None else ""))
    return float(match.group()) if match else None


def _norm(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def parse_date(value):
    try:
        return datetime.strptime(str(value).strip()[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def parse_cgpa(raw):
    """Return (value on the 4.0 scale or None, note).

    '3.80 / 4.00' -> 3.8 ; '4.5/5' -> 3.6 ; '3.4' -> 3.4 (assumed 4.0 scale) ;
    '8.2' (no scale) -> None.
    """
    text = str(raw or "").strip()
    if not text:
        return None, "empty"
    pair = re.search(r"(\d+(?:\.\d+)?)\s*(?:/|out of)\s*(\d+(?:\.\d+)?)", text, re.I)
    if pair:
        got, scale = float(pair.group(1)), float(pair.group(2))
        if scale <= 0 or got > scale:
            return None, "the value is larger than its scale"
        return round(got / scale * 4.0, 2), f"converted from {got:g}/{scale:g}"
    number = _first_number(text)
    if number is None:
        return None, "not a number"
    if number <= 4.0:
        return round(number, 2), "4.0 scale assumed because no scale was given"
    return None, f"{number:g} has no scale; write it like {number:g} / 5.00"


def classify_degree(raw):
    """Return 'phd', 'master', 'bachelor' or None from free text like 'BSc in CSE'."""
    t = str(raw or "").lower()
    if re.search(r"ph\.?\s?d|doctor", t):
        return "phd"
    if re.search(r"\b(msc|m\.sc|m sc|mphil|m\.phil|meng|m\.eng|mba|ms|m\.s)\b|master", t):
        return "master"
    if re.search(r"\b(bsc|b\.sc|b sc|beng|b\.eng|btech|b\.tech|ba|b\.a)\b|bachelor|undergrad", t):
        return "bachelor"
    return None


def _stem(text):
    """Lower-case words with a trailing plural 's' removed (databases -> database)."""
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w
                    for w in _norm(text).split())


def _course_matches(prereq, courses):
    p = _stem(prereq)
    if not p:
        return True
    for course in courses:
        c = _stem(course)
        if not c:
            continue
        if p in c or (len(c) >= 4 and c in p):
            return True
        if set(p.split()) <= set(c.split()):
            return True
    return False


# ----------------------------------------------------------------------------
# Versions (used to mark reports stale)
# ----------------------------------------------------------------------------
def _fingerprint(payload):
    text = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha1(f"{ENGINE_VERSION}|{text}".encode()).hexdigest()[:8]


def profile_version(profile):
    profile = profile or {}
    return _fingerprint({k: profile.get(k) for k in PROFILE_FIELDS})


def rule_version(program):
    return _fingerprint({k: program.get(k) for k in RULE_FIELDS})


# ----------------------------------------------------------------------------
# Condition builder
# ----------------------------------------------------------------------------
def _cond(key, label, status, student, required_text, template, source, **fmt):
    return {
        "key": key,
        "label": label,
        "status": status,
        "student_value": student,
        "required_value": required_text,
        "template": template,
        "explanation": EXPLAIN[template].format(**fmt),
        "source": source,
    }


# ----------------------------------------------------------------------------
# HARD requirement rules
# ----------------------------------------------------------------------------
def check_degree(profile, program, src):
    raw = (profile.get("degree_level") or "").strip()
    have = classify_degree(raw)
    level = program.get("degree_level")
    need = "a bachelor's degree" if level == "Master's" else "a master's degree"
    required = "Bachelor's or higher" if level == "Master's" else "Master's (usually)"
    names = {"bachelor": "bachelor's", "master": "master's", "phd": "PhD"}
    if have is None:
        return _cond("degree", "Prior degree", CONFIRM, raw or "Not set", required,
                     "degree.profile_unreadable", src, raw=raw or "empty")
    if level == "PhD" and have == "bachelor":
        return _cond("degree", "Prior degree", CONFIRM, names[have], required,
                     "degree.phd_route", src, have=names[have])
    return _cond("degree", "Prior degree", MEETS, names[have], required,
                 "degree.meets", src, have=names[have], level=level, need=need)


def check_cgpa(profile, program, src):
    required = program.get("min_cgpa_4")
    orig = program.get("original_grade_requirement") or "not published"
    value, note = parse_cgpa(profile.get("cgpa"))
    shown = f"{value:.2f} / 4.00" if value is not None else (profile.get("cgpa") or "Not set")
    req_text = f"{required:g} / 4.00" if required is not None else "Not published"

    if program.get("equivalence_ambiguous"):
        return _cond("cgpa", "Minimum CGPA", CONFIRM, shown, req_text,
                     "cgpa.ambiguous", src, orig=orig)
    if required is None:
        return _cond("cgpa", "Minimum CGPA", CONFIRM, shown, req_text,
                     "cgpa.program_unknown", src, orig=orig)
    if value is None:
        return _cond("cgpa", "Minimum CGPA", CONFIRM, shown, req_text,
                     "cgpa.profile_missing", src, note=note)
    ok = value + 1e-9 >= required
    return _cond("cgpa", "Minimum CGPA", MEETS if ok else NOT_MET, shown, req_text,
                 "cgpa.meets" if ok else "cgpa.not_met", src,
                 value=f"{value:.2f}", required=f"{required:g}")


def _score(profile, field, low, high):
    number = _first_number(profile.get(field))
    if number is None:
        return None, "empty" if not str(profile.get(field) or "").strip() else "not a number"
    if not low <= number <= high:
        return None, f"{number:g} is outside {low:g}-{high:g}"
    return number, ""


def check_ielts(profile, program, src):
    required = program.get("ielts_min")
    score, note = _score(profile, "ielts_score", 0, 9)
    shown = f"{score:g}" if score is not None else "Not set"
    req_text = f"{required:g}" if required is not None else "Not published"
    if required is None:
        return _cond("ielts", "IELTS minimum", CONFIRM, shown, req_text,
                     "ielts.program_unknown", src)
    if score is None:
        return _cond("ielts", "IELTS minimum", CONFIRM, shown, req_text,
                     "ielts.profile_missing", src, note=note)
    ok = score + 1e-9 >= required
    return _cond("ielts", "IELTS minimum", MEETS if ok else NOT_MET, shown, req_text,
                 "ielts.meets" if ok else "ielts.not_met", src,
                 value=f"{score:g}", required=f"{required:g}")


def check_gre(profile, program, src):
    policy = program.get("gre_policy") or "Unknown"
    gre_min = program.get("gre_min")
    score, note = _score(profile, "gre_score", 260, 340)
    shown = f"{score:g}" if score is not None else "Not set"
    if policy == "Optional":
        return _cond("gre", "GRE policy", MEETS, shown, "Optional", "gre.optional", src)
    if policy == "Not accepted":
        return _cond("gre", "GRE policy", MEETS, shown, "Not accepted", "gre.not_accepted", src)
    if policy != "Required":
        return _cond("gre", "GRE policy", CONFIRM, shown, "Not published", "gre.unknown", src)

    req_text = f"Required, min {gre_min:g}" if gre_min is not None else "Required"
    if score is None:
        return _cond("gre", "GRE policy", CONFIRM, shown, req_text,
                     "gre.profile_missing", src, note=note)
    if gre_min is None:
        return _cond("gre", "GRE policy", MEETS, shown, req_text, "gre.required_no_min", src)
    ok = score + 1e-9 >= gre_min
    return _cond("gre", "GRE policy", MEETS if ok else NOT_MET, shown, req_text,
                 "gre.meets" if ok else "gre.not_met", src,
                 value=f"{score:g}", required=f"{gre_min:g}")


def check_validity(test, profile, program, src, ref):
    """Test validity follows the TARGET PROGRAM's published policy."""
    prefix = test.lower()
    years = program.get("test_validity_years")
    valid_until = parse_date(profile.get(f"{prefix}_valid_until"))
    test_date = parse_date(profile.get(f"{prefix}_test_date"))
    label = f"{test} validity"
    req_text = f"{years:g} year(s)" if years is not None else "Not published"
    ref_text = ref.isoformat()
    shown = (f"valid until {valid_until.isoformat()}" if valid_until
             else (f"tested {test_date.isoformat()}" if test_date else "No dates"))

    if valid_until is None and test_date is None:
        return _cond(prefix + "_validity", label, CONFIRM, shown, req_text,
                     "validity.profile_missing", src, test=test)
    if valid_until and valid_until < ref:
        return _cond(prefix + "_validity", label, NOT_MET, shown, req_text,
                     "validity.expired_own", src, test=test,
                     valid_until=valid_until.isoformat(), ref=ref_text)
    if years is None:
        return _cond(prefix + "_validity", label, CONFIRM, shown, req_text,
                     "validity.policy_unknown", src, test=test,
                     valid_until=valid_until.isoformat() if valid_until else "not set")
    if test_date is None:
        return _cond(prefix + "_validity", label, CONFIRM, shown, req_text,
                     "validity.need_test_date", src, test=test, years=f"{years:g}")
    expiry = test_date + timedelta(days=round(365.25 * years))
    ok = expiry >= ref
    return _cond(prefix + "_validity", label, MEETS if ok else NOT_MET, shown, req_text,
                 "validity.meets" if ok else "validity.expired_policy", src,
                 test=test, years=f"{years:g}", expiry=expiry.isoformat(), ref=ref_text)


def check_prerequisites(profile, program, src):
    prereqs = program.get("prerequisite_subjects") or []
    courses = profile.get("completed_courses") or []
    if not prereqs:
        return _cond("prereq", "Prerequisite subjects", MEETS, "—", "None listed",
                     "prereq.none", src)
    req_text = ", ".join(prereqs)
    if not courses:
        return _cond("prereq", "Prerequisite subjects", CONFIRM, "No courses listed", req_text,
                     "prereq.profile_missing", src, missing=req_text)
    missing = [p for p in prereqs if not _course_matches(p, courses)]
    if missing:
        return _cond("prereq", "Prerequisite subjects", NOT_MET,
                     f"{len(prereqs) - len(missing)} of {len(prereqs)} covered", req_text,
                     "prereq.not_met", src, missing=", ".join(missing))
    return _cond("prereq", "Prerequisite subjects", MEETS, f"{len(prereqs)} of {len(prereqs)} covered",
                 req_text, "prereq.meets", src, list=req_text)


def evaluate_program(profile, program, ref):
    src = program.get("source_url") or ""
    conditions = [
        check_degree(profile, program, src),
        check_cgpa(profile, program, src),
        check_ielts(profile, program, src),
    ]
    # IELTS validity only matters once the program publishes an IELTS minimum.
    if program.get("ielts_min") is not None:
        conditions.append(check_validity("IELTS", profile, program, src, ref))
    conditions.append(check_gre(profile, program, src))
    # GRE validity only matters when GRE is required and a score exists.
    if program.get("gre_policy") == "Required" and _score(profile, "gre_score", 260, 340)[0] is not None:
        conditions.append(check_validity("GRE", profile, program, src, ref))
    conditions.append(check_prerequisites(profile, program, src))
    return conditions


def summarize(conditions):
    unmet = sum(c["status"] == NOT_MET for c in conditions)
    confirm = sum(c["status"] == CONFIRM for c in conditions)
    met = sum(c["status"] == MEETS for c in conditions)
    if unmet:
        label, group = OVERALL_UNMET, 2
    elif confirm:
        label, group = OVERALL_CONFIRM, 1
    else:
        label, group = OVERALL_ALL_MET, 0
    return {"label": label, "group": group, "met": met, "unmet": unmet,
            "confirm": confirm, "total": len(conditions)}


# Words a student may write in "research interests" for each approved subject.
# Short words (<= 3 letters) must match as whole words; longer ones as word parts.
SUBJECT_KEYWORDS = {
    "Computer Science": ["computer science", "algorithm", "theory", "programming", "computing"],
    "Artificial Intelligence & ML": ["artificial intelligence", "ai", "ml", "machine learning", "deep learning",
                                     "neural", "nlp", "natural language", "reinforcement", "generative", "llm"],
    "Data Science": ["data science", "data mining", "big data", "analytic", "statistic", "data analysis"],
    "Cybersecurity": ["cyber", "security", "cryptograph", "malware", "intrusion", "privacy", "forensic"],
    "Software Engineering": ["software", "devops", "testing", "web development", "agile", "requirement"],
    "Computer Networks": ["network", "wireless", "iot", "internet of things", "5g", "protocol"],
    "Cloud & Distributed Systems": ["cloud", "distributed", "parallel", "blockchain", "microservice", "serverless"],
    "Human-Computer Interaction": ["hci", "human computer", "usability", "user experience", "ux",
                                   "interaction", "accessibility"],
    "Robotics & Computer Vision": ["robot", "vision", "image", "autonomous", "perception", "drone"],
    "Information Systems": ["information system", "enterprise", "erp", "business intelligence"],
}


def interest_matches_program(interest, program):
    """True if one free-text research interest fits the program's subjects or name."""
    text = _stem(interest)
    if not text:
        return False
    padded = f" {text} "
    tags = program.get("subject_tags") or []
    # 1. the interest names a subject/program word directly
    haystack = _stem(" ".join(tags + [program.get("program_name", "")]))
    if text in haystack:
        return True
    # 2. the interest contains a keyword that belongs to one of the program's subjects
    for subject in tags:
        for keyword in SUBJECT_KEYWORDS.get(subject, []) + [subject]:
            kw = _stem(keyword)
            if (f" {kw} " in padded) if len(kw) <= 3 else (kw in text):
                return True
    return False


# ----------------------------------------------------------------------------
# PREFERENCE scoring (only for programs with no failed hard requirement)
# ----------------------------------------------------------------------------
def preference_score(profile, program, prefs):
    tags = program.get("subject_tags") or []
    haystack = _norm(" ".join(tags + [program.get("program_name", "")]))
    active, earned, breakdown = 0.0, 0.0, []

    pref_subjects = prefs.get("subjects") or []
    interests = profile.get("research_interests") or []
    if pref_subjects:
        share = len([s for s in pref_subjects if s in tags]) / len(pref_subjects)
        detail = f"{round(share * len(pref_subjects))} of {len(pref_subjects)} preferred subjects covered"
    elif interests:
        hits = sum(1 for i in interests if interest_matches_program(i, program))
        counted = min(len(interests), 3)
        share = min(hits, counted) / counted
        detail = f"{hits} of your {len(interests)} research interest(s) matched this program's subjects"
    else:
        share = None
    if share is not None:
        w = PREF_WEIGHTS["subject"]
        active += w
        earned += w * share
        breakdown.append({"name": "Subject fit", "weight": w, "earned": round(w * share, 1), "detail": detail})

    if prefs.get("countries"):
        hit = program.get("country") in prefs["countries"]
        w = PREF_WEIGHTS["country"]
        active += w
        earned += w if hit else 0
        breakdown.append({"name": "Country", "weight": w, "earned": w if hit else 0,
                          "detail": f"{program.get('country')} is {'in' if hit else 'not in'} your preferred countries"})

    if (prefs.get("intake") or "").strip():
        want = prefs["intake"].strip().lower()
        hit = want in str(program.get("intake", "")).lower()
        w = PREF_WEIGHTS["intake"]
        active += w
        earned += w if hit else 0
        breakdown.append({"name": "Intake", "weight": w, "earned": w if hit else 0,
                          "detail": f"Program intake is {program.get('intake')}"})

    if not active:
        return None, []
    return round(earned / active * 100), breakdown


# ----------------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------------
def run_check(profile, programs, prefs, ref=None):
    """Evaluate hard requirements for every program first, THEN rank by preference."""
    profile = profile or {}
    prefs = prefs or {}
    ref = ref or date.today()
    items = []
    for program in programs:
        conditions = evaluate_program(profile, program, ref)
        summary = summarize(conditions)
        item = {
            "program_id": program["id"],
            "program_name": program.get("program_name", ""),
            "institution_name": program.get("institution_name", ""),
            "country": program.get("country", ""),
            "degree_level": program.get("degree_level", ""),
            "intake": program.get("intake", ""),
            "source_url": program.get("source_url", ""),
            "rule_version": rule_version(program),
            "conditions": conditions,
            "hard_summary": summary,
            "preference_score": None,
            "preference_breakdown": [],
            "rank": None,
        }
        if summary["group"] < 2:                       # hard rules first ...
            item["preference_score"], item["preference_breakdown"] = \
                preference_score(profile, program, prefs)   # ... then preferences
        items.append(item)

    rankable = [i for i in items if i["hard_summary"]["group"] < 2]
    rankable.sort(key=lambda i: (i["hard_summary"]["group"],
                                 -(i["preference_score"] or 0),
                                 i["program_name"].lower()))
    for position, item in enumerate(rankable, start=1):
        item["rank"] = position
    unranked = sorted([i for i in items if i["hard_summary"]["group"] == 2],
                      key=lambda i: (i["hard_summary"]["unmet"], i["program_name"].lower()))
    return rankable + unranked


def program_data_gaps(program):
    """Which published facts are missing from a program record (admin insight).
    These are exactly the gaps that force 'Needs confirmation' for students."""
    gaps = []
    if program.get("equivalence_ambiguous"):
        gaps.append("CGPA equivalence is ambiguous")
    elif program.get("min_cgpa_4") is None:
        gaps.append("No minimum CGPA (4.0 scale)")
    if program.get("ielts_min") is None:
        gaps.append("No IELTS minimum")
    if program.get("test_validity_years") is None:
        gaps.append("No test-validity period")
    if (program.get("gre_policy") or "Unknown") == "Unknown":
        gaps.append("GRE policy unknown")
    return gaps