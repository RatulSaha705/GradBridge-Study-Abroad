# Reuse the approved lists so the whole platform keeps ONE source of truth.
from ..programs.program_constants import (  # noqa: F401
    APPROVED_DESTINATIONS,
    APPROVED_IT_SUBJECTS,
)

# Bump this when the rules in checker_engine.py change. It is mixed into every
# rule version, so reports made with older logic automatically become stale.
ENGINE_VERSION = "1.1"

# ---- the three condition results required by the spec ----------------------
MEETS = "Meets published criterion"
NOT_MET = "Does not meet"
CONFIRM = "Needs confirmation"

# ---- overall result of ONE program (never an admission probability) --------
OVERALL_ALL_MET = "All hard requirements met"
OVERALL_CONFIRM = "Needs confirmation"
OVERALL_UNMET = "Some hard requirements not met"

MAX_PROGRAMS_PER_CHECK = 10
MAX_REPORTS_PER_STUDENT = 25
MAX_TITLE_LENGTH = 80

# Preference weights (points out of 100). Only the preferences the student
# actually provides are used; the weights are re-normalised over those.
PREF_WEIGHTS = {"subject": 50, "country": 30, "intake": 20}

# Profile fields that influence a check -> a change to any of them makes a
# saved report stale.
PROFILE_FIELDS = (
    "cgpa", "degree_level", "completed_courses", "research_interests",
    "ielts_score", "ielts_valid_until", "ielts_test_date",
    "gre_score", "gre_valid_until", "gre_test_date",
)

# Program fields that influence a check -> a change to any of them makes the
# matching item of a saved report stale.
RULE_FIELDS = (
    "status", "degree_level", "subject_tags", "intake", "country",
    "min_cgpa_4", "equivalence_ambiguous", "original_grade_requirement",
    "ielts_min", "gre_policy", "gre_min", "test_validity_years",
    "prerequisite_subjects",
)

# ---- template-based explanations (no free text is generated) ---------------
EXPLAIN = {
    # prior degree
    "degree.meets": "Your profile lists a {have} degree. A {level} program normally requires {need}.",
    "degree.profile_unreadable": "Your profile's degree field (\"{raw}\") could not be read as a bachelor's, master's or PhD. Update it so this can be checked.",
    "degree.phd_route": "A PhD program usually asks for a master's degree, but your profile shows a {have}. Some institutions admit bachelor's graduates directly, so confirm with the university.",
    # CGPA
    "cgpa.meets": "Your CGPA converts to {value} on the 4.0 scale, which is at or above the published minimum of {required}.",
    "cgpa.not_met": "Your CGPA converts to {value} on the 4.0 scale, below the published minimum of {required}.",
    "cgpa.profile_missing": "No usable CGPA is on your profile ({note}). Enter it like 3.80 / 4.00.",
    "cgpa.program_unknown": "The program record does not publish a minimum CGPA on the universal scale (published grade rule: {orig}).",
    "cgpa.ambiguous": "Grade equivalence for this institution is ambiguous, so it must be confirmed with the institution (published grade rule: {orig}).",
    # IELTS
    "ielts.meets": "Your IELTS score of {value} is at or above the published minimum of {required}.",
    "ielts.not_met": "Your IELTS score of {value} is below the published minimum of {required}.",
    "ielts.profile_missing": "No usable IELTS score is on your profile ({note}), so this cannot be evaluated.",
    "ielts.program_unknown": "The program record does not publish an IELTS minimum.",
    # GRE
    "gre.meets": "Your GRE score of {value} is at or above the published minimum of {required}.",
    "gre.not_met": "Your GRE score of {value} is below the published minimum of {required}.",
    "gre.required_no_min": "GRE is required and you have a score on file. The program does not publish a minimum score.",
    "gre.profile_missing": "GRE is required by this program but no usable GRE score is on your profile ({note}).",
    "gre.optional": "GRE is optional for this program, so no score is needed to meet this criterion.",
    "gre.not_accepted": "This program does not accept GRE scores, so none is needed.",
    "gre.unknown": "The program record does not publish its GRE policy.",
    # test validity
    "validity.meets": "Your {test} result stays valid under the program's {years}-year policy until {expiry}, which covers {ref}.",
    "validity.expired_own": "Your {test} validity date ({valid_until}) is before {ref}, so the result will have expired.",
    "validity.expired_policy": "Under the program's {years}-year policy your {test} result expires on {expiry}, before {ref}.",
    "validity.need_test_date": "The program accepts tests for {years} year(s), but your profile has no {test} test date to measure that from. Add the test date.",
    "validity.policy_unknown": "The program record does not publish a test-validity period. Your {test} validity date is {valid_until}.",
    "validity.profile_missing": "Your profile has no {test} validity date or test date, so validity cannot be evaluated.",
    # prerequisites
    "prereq.none": "The program record lists no prerequisite subjects.",
    "prereq.meets": "Your completed courses cover all listed prerequisites ({list}).",
    "prereq.not_met": "No completed course on your profile matched: {missing}. If you studied them under a different course name, add that name to your profile.",
    "prereq.profile_missing": "Your profile lists no completed courses, so these prerequisites cannot be checked: {missing}.",
}

SCORING_NOTES = [
    ("Subject fit", PREF_WEIGHTS["subject"],
     "Share of your preferred subjects covered by the program's subject tags. If you pick none, "
     "your profile research interests are matched instead, using keywords such as ML, security or cloud "
     "(the share of up to 3 interests that match)."),
    ("Country", PREF_WEIGHTS["country"], "The program is in one of your preferred countries."),
    ("Intake", PREF_WEIGHTS["intake"], "The program's intake contains your preferred intake text (for example, Fall 2027)."),
]