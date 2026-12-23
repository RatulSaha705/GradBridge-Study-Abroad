import hashlib
import json
import re
from bson import ObjectId
from ...db import get_db
from ..scholarships.scholarship_catalog_db import today_iso

STOPWORDS = {
    "what", "which", "where", "when", "who", "how", "why", "the", "for", "this",
    "that", "are", "and", "with", "from", "about", "best", "good", "can", "you",
    "tell", "show", "find", "give", "some", "options", "option", "need", "want",
    "does", "have", "any", "into", "their", "they", "there", "please", "help",
}


def _fingerprint(payload: dict) -> str:
    """Short deterministic version tag over approved public fields."""
    raw = json.dumps(payload, sort_keys=True, default=str)
    return "v-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]


def _public_scholarship_fields(doc: dict) -> dict:
    return {
        "title": doc.get("title", ""),
        "destination": doc.get("destination", ""),
        "institution": doc.get("institution", ""),
        "intake": doc.get("intake", ""),
        "degree_level": doc.get("degree_level", ""),
        "subject_tags": doc.get("subject_tags") or [],
        "funding_coverage": doc.get("funding_coverage", ""),
        "nationality_restrictions": doc.get("nationality_restrictions", ""),
        "deadline": doc.get("deadline", ""),
        "deadline_timezone": doc.get("deadline_timezone", ""),
        "official_url": doc.get("official_url", ""),
        "last_verification_date": doc.get("last_verification_date", ""),
        "notes": doc.get("notes", ""),
    }


def _public_program_fields(doc: dict) -> dict:
    return {
        "program_name": doc.get("program_name", ""),
        "institution_name": doc.get("institution_name") or doc.get("institution", ""),
        "country": doc.get("country", ""),
        "degree_level": doc.get("degree_level", ""),
        "subject_tags": doc.get("subject_tags") or [],
        "intake": doc.get("intake", ""),
        "original_grade_requirement": doc.get("original_grade_requirement", ""),
        "min_cgpa_4": doc.get("min_cgpa_4", ""),
        "ielts_min": doc.get("ielts_min", ""),
        "gre_policy": doc.get("gre_policy", ""),
        "test_validity_years": doc.get("test_validity_years", ""),
        "prerequisite_subjects": doc.get("prerequisite_subjects", ""),
        "tuition_amount": doc.get("tuition_amount", ""),
        "tuition_currency": doc.get("tuition_currency", ""),
        "tuition_period": doc.get("tuition_period", ""),
        "entry_requirements": doc.get("entry_requirements", ""),
        "source_url": doc.get("source_url", ""),
        "last_verification_date": doc.get("last_verification_date", ""),
    }


def _public_professor_fields(doc: dict) -> dict:
    return {
        "name": doc.get("name", ""),
        "title": doc.get("title", ""),
        "country": doc.get("country", ""),
        "institution": doc.get("institution", ""),
        "department": doc.get("department", ""),
        "research_areas": doc.get("research_areas") or [],
        "lab_name": doc.get("lab_name", ""),
        "ra_ta_available": bool(doc.get("ra_ta_available")),
        "ra_positions_label": doc.get("ra_positions_label", ""),
        "has_ongoing_grants": bool(doc.get("has_ongoing_grants")),
        "ongoing_grants": doc.get("ongoing_grants") or [],
        "verification_status": doc.get("verification_status", ""),
        "contact_email": doc.get("contact_email", ""),
        "official_url": doc.get("official_url", ""),
    }


def _public_faq_fields(doc: dict) -> dict:
    return {
        "title": doc.get("title", ""),
        "category": doc.get("category", ""),
        "scope_type": doc.get("scope_type", "general"),
        "scope_value": doc.get("scope_value", ""),
        "body": doc.get("body", ""),
        "official_url": doc.get("official_url", ""),
        "version": doc.get("version", 1),
    }


def list_in_scope_catalog_choices() -> dict:
    """Return all approved/published scholarships, programs, and professors for the optional dropdown."""
    db = get_db()
    schs = list(
        db.scholarships.find(
            {"status": "published"},
            {"title": 1, "destination": 1, "degree_level": 1},
        ).sort("title", 1)
    )
    progs = list(
        db.programs.find(
            {"status": "published"},
            {"program_name": 1, "institution_name": 1, "institution": 1, "country": 1},
        ).sort("program_name", 1)
    )
    profs = list(
        db.professors.find(
            {},
            {"name": 1, "institution": 1, "country": 1, "ra_ta_available": 1},
        ).sort("name", 1)
    )
    return {
        "scholarships": [
            {
                "key": f"scholarship:{str(s['_id'])}",
                "id": str(s["_id"]),
                "label": f"{s.get('title', 'Scholarship')} ({s.get('destination', '')})",
            }
            for s in schs
        ],
        "programs": [
            {
                "key": f"program:{str(p['_id'])}",
                "id": str(p["_id"]),
                "label": f"{p.get('program_name', 'Program')} — {p.get('institution_name') or p.get('institution', '')} ({p.get('country', '')})",
            }
            for p in progs
        ],
        "professors": [
            {
                "key": f"professor:{str(pr['_id'])}",
                "id": str(pr["_id"]),
                "label": f"{pr.get('name', 'Professor')} — {pr.get('institution', '')} ({pr.get('country', '')})"
                + (" · RA/TA Open" if pr.get("ra_ta_available") else ""),
            }
            for pr in profs
        ],
    }


def get_source_current_version(source_key: str) -> str | None:
    """Compute the live version tag for a scholarship, program, professor, FAQ, or RA post."""
    if ":" not in source_key:
        return None
    kind, sid = source_key.split(":", 1)
    if not ObjectId.is_valid(sid):
        return None
    db = get_db()
    oid = ObjectId(sid)

    if kind == "scholarship":
        doc = db.scholarships.find_one({"_id": oid, "status": "published"})
        return _fingerprint(_public_scholarship_fields(doc)) if doc else None

    if kind == "program":
        doc = db.programs.find_one({"_id": oid, "status": "published"})
        return _fingerprint(_public_program_fields(doc)) if doc else None

    if kind == "professor":
        doc = db.professors.find_one({"_id": oid})
        return _fingerprint(_public_professor_fields(doc)) if doc else None

    if kind == "faq":
        doc = db.assistant_faqs.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        return f"v{doc.get('version', 1)}-{_fingerprint(_public_faq_fields(doc))[2:6]}"

    if kind == "opportunity":
        doc = db.research_opportunities.find_one({"_id": oid, "status": "Open"})
        return _fingerprint(_public_opportunity_fields(doc)) if doc else None

    return None


def _format_scholarship_source(doc: dict, idx: int) -> tuple[dict, str]:
    rid = str(doc["_id"])
    fields = _public_scholarship_fields(doc)
    version = _fingerprint(fields)
    s_key = f"scholarship:{rid}"
    meta = {
        "source_key": s_key,
        "kind": "scholarship",
        "id": rid,
        "title": fields["title"],
        "version": version,
        "internal_url": f"/scholarships/{rid}",
        "official_url": fields["official_url"],
        "verified_date": fields["last_verification_date"],
    }
    text = "\n".join([
        f"[SOURCE {idx}: Published Scholarship | ID: {s_key} | Version: {version}]",
        f"Title: {fields['title']}",
        f"Institution / Funder: {fields['institution']}",
        f"Destination: {fields['destination']}",
        f"Degree Level: {fields['degree_level']}",
        f"Intake: {fields['intake']}",
        f"Subject Areas: {', '.join(fields['subject_tags']) or 'Not specified'}",
        f"Funding Coverage: {fields['funding_coverage']}",
        f"Nationality / Eligibility: {fields['nationality_restrictions']}",
        f"Deadline: {fields['deadline']} ({fields['deadline_timezone'] or 'timezone not specified'})",
        f"Official Application URL: {fields['official_url']}",
        f"Last Verified Date: {fields['last_verification_date']}",
        f"Published Notes: {fields['notes'] or 'None'}",
    ])
    return meta, text


def _format_program_source(doc: dict, idx: int) -> tuple[dict, str]:
    rid = str(doc["_id"])
    fields = _public_program_fields(doc)
    version = _fingerprint(fields)
    s_key = f"program:{rid}"
    title = f"{fields['program_name']} — {fields['institution_name']}"
    meta = {
        "source_key": s_key,
        "kind": "program",
        "id": rid,
        "title": title,
        "version": version,
        "internal_url": f"/programs/{rid}",
        "official_url": fields["source_url"],
        "verified_date": fields["last_verification_date"],
    }
    tuition_str = (
        f"{fields['tuition_amount']} {fields['tuition_currency']} ({fields['tuition_period']})"
        if str(fields["tuition_amount"]).strip() != ""
        else "Not published / Unknown"
    )
    text = "\n".join([
        f"[SOURCE {idx}: Published Program | ID: {s_key} | Version: {version}]",
        f"Program Name: {fields['program_name']}",
        f"Institution: {fields['institution_name']}",
        f"Destination Country: {fields['country']}",
        f"Degree Level: {fields['degree_level']}",
        f"Intake: {fields['intake']}",
        f"Subject Areas: {', '.join(fields['subject_tags']) or 'Not specified'}",
        f"Original Grade Requirement: {fields['original_grade_requirement'] or 'Not specified'}",
        f"Minimum CGPA (4.0 scale): {fields['min_cgpa_4'] if fields['min_cgpa_4'] not in ('', None) else 'Not converted / check official scale'}",
        f"Minimum IELTS: {fields['ielts_min'] if fields['ielts_min'] not in ('', None) else 'Not specified'}",
        f"GRE Policy: {fields['gre_policy'] or 'Not specified'}",
        f"Prerequisite Subjects: {fields['prerequisite_subjects'] or 'Not specified'}",
        f"Published Tuition: {tuition_str}",
        f"Entry Requirements Summary: {fields['entry_requirements'] or 'None'}",
        f"Official Program URL: {fields['source_url']}",
        f"Last Verified Date: {fields['last_verification_date']}",
    ])
    return meta, text


def _format_professor_source(doc: dict, idx: int) -> tuple[dict, str]:
    rid = str(doc["_id"])
    fields = _public_professor_fields(doc)
    version = _fingerprint(fields)
    s_key = f"professor:{rid}"
    title = f"{fields['name']} ({fields['institution']})"
    meta = {
        "source_key": s_key,
        "kind": "professor",
        "id": rid,
        "title": title,
        "version": version,
        "internal_url": f"/professors/{rid}",
        "official_url": fields["official_url"],
        "verified_date": fields["verification_status"],
    }
    ra_text = (
        f"Yes — {fields['ra_positions_label'] or 'RA/TA openings listed'}"
        if fields["ra_ta_available"]
        else "No open RA/TA role currently listed"
    )
    grants_text = ", ".join(fields["ongoing_grants"]) if fields["ongoing_grants"] else "None listed"
    text = "\n".join([
        f"[SOURCE {idx}: Professor & Research Lab | ID: {s_key} | Version: {version}]",
        f"Professor: {fields['name']} ({fields['title']})",
        f"Institution: {fields['institution']} — {fields['department']} ({fields['country']})",
        f"Lab Name: {fields['lab_name'] or 'Not specified'}",
        f"Research Areas: {', '.join(fields['research_areas']) or 'Not specified'}",
        f"RA / TA Positions Available: {ra_text}",
        f"Ongoing Grants: {grants_text}",
        f"Verification Status: {fields['verification_status'] or 'Directory Sourced'}",
        f"Public Contact Email: {fields['contact_email'] or 'See profile'}",
        f"Official Lab / Faculty URL: {fields['official_url']}",
    ])
    return meta, text


def _score_doc_against_tokens(haystack: str, tokens: list[str]) -> int:
    low = haystack.lower()
    score = 0
    for t in tokens:
        if t in low:
            score += 2
    return score


def _extract_query_tokens(query_text: str) -> list[str]:
    raw_tokens = re.findall(r"[A-Za-z0-9\+\#]{2,}", (query_text or "").lower())
    tokens = [t for t in raw_tokens if t not in STOPWORDS]
    # Map common Bangla keywords to English catalog terms so Bangla discovery queries match cleanly
    bn_map = {
        "জার্মানি": "germany",
        "আমেরিকা": "usa",
        "যুক্তরাষ্ট্র": "usa",
        "কানাডা": "canada",
        "অস্ট্রেলিয়া": "australia",
        "মাস্টার্স": "master",
        "পিএইচডি": "phd",
        "কম্পিউটার": "computer",
        "এআই": "artificial intelligence",
        "প্রফেসর": "professor",
        "রিসার্চ": "research",
        "ফান্ডিং": "funding",
        "বৃত্তি": "scholarship",
        "স্কলারশিপ": "scholarship",
    }
    q_low = (query_text or "").lower()
    for bn, en in bn_map.items():
        if bn in q_low:
            tokens.extend(en.split())
    return list(dict.fromkeys(tokens))


def retrieve_discovery_context(query_text: str, faq_category: str = "") -> dict | None:
    """
    Discovery mode ('catalog:all'): retrieve matching published scholarships,
    published programs, professors/RA labs, and approved FAQs from MongoDB.
    """
    db = get_db()
    tokens = _extract_query_tokens(query_text)
    q_low = (query_text or "").lower()

    schs = list(db.scholarships.find({"status": "published"}))
    progs = list(db.programs.find({"status": "published"}))
    profs = list(db.professors.find({}))

    # Score scholarships
    scored_schs = []
    for s in schs:
        hay = " ".join([
            str(s.get("title", "")), str(s.get("destination", "")),
            str(s.get("institution", "")), str(s.get("degree_level", "")),
            " ".join(s.get("subject_tags") or []), str(s.get("funding_coverage", "")),
            str(s.get("notes", "")),
        ])
        scored_schs.append((_score_doc_against_tokens(hay, tokens), s))
    scored_schs.sort(key=lambda x: x[0], reverse=True)

    # Score programs
    scored_progs = []
    for p in progs:
        hay = " ".join([
            str(p.get("program_name", "")), str(p.get("institution_name") or p.get("institution", "")),
            str(p.get("country", "")), str(p.get("degree_level", "")),
            " ".join(p.get("subject_tags") or []), str(p.get("entry_requirements", "")),
        ])
        scored_progs.append((_score_doc_against_tokens(hay, tokens), p))
    scored_progs.sort(key=lambda x: x[0], reverse=True)

    # Score professors (boost RA/TA open if query mentions professor/RA/TA/research/lab)
    wants_prof = any(k in q_low for k in ["professor", "prof", "ra", "ta", "research", "lab", "grant", "supervisor", "প্রফেসর", "রিসার্চ"])
    scored_profs = []
    for pr in profs:
        hay = " ".join([
            str(pr.get("name", "")), str(pr.get("title", "")), str(pr.get("country", "")),
            str(pr.get("institution", "")), str(pr.get("lab_name", "")),
            " ".join(pr.get("research_areas") or []), str(pr.get("ra_positions_label", "")),
            " ".join(pr.get("ongoing_grants") or []),
        ])
        sc = _score_doc_against_tokens(hay, tokens)
        if pr.get("ra_ta_available"):
            sc += 2 if wants_prof else 1
        scored_profs.append((sc, pr))
    scored_profs.sort(key=lambda x: x[0], reverse=True)

    sources = []
    passages = []
    idx = 1

    # Pick top matching items (up to 3 scholarships, 3 programs, 3 professors)
    sch_limit = 2 if wants_prof else 3
    prog_limit = 2 if wants_prof else 3
    prof_limit = 4 if wants_prof else 2

    for _, s in scored_schs[:sch_limit]:
        m, t = _format_scholarship_source(s, idx)
        sources.append(m)
        passages.append(t)
        idx += 1

    for _, p in scored_progs[:prog_limit]:
        m, t = _format_program_source(p, idx)
        sources.append(m)
        passages.append(t)
        idx += 1

    for _, pr in scored_profs[:prof_limit]:
        m, t = _format_professor_source(pr, idx)
        sources.append(m)
        passages.append(t)
        idx += 1

    # Add up to 2 relevant published FAQs
    faq_q = {"status": "published"}
    if faq_category and faq_category != "general":
        faq_q["category"] = {"$in": [faq_category, "general"]}
    for fdoc in db.assistant_faqs.find(faq_q).limit(2):
        ff = _public_faq_fields(fdoc)
        fid = str(fdoc["_id"])
        f_key = f"faq:{fid}"
        f_ver = f"v{ff['version']}-{_fingerprint(ff)[2:6]}"
        sources.append({
            "source_key": f_key,
            "kind": "faq",
            "id": fid,
            "title": ff["title"],
            "version": f_ver,
            "internal_url": "",
            "official_url": ff["official_url"],
            "verified_date": "",
        })
        passages.append(
            f"[SOURCE {idx}: Approved GradBridge FAQ | ID: {f_key} | Version: {f_ver}]\n"
            f"FAQ Title: {ff['title']}\nDetails: {ff['body']}"
        )
        idx += 1

    if not sources:
        return None

    source_versions = {s["source_key"]: s["version"] for s in sources}
    return {
        "record_key": "catalog:all",
        "record_kind": "catalog",
        "record_id": "all",
        "primary_title": "All published catalog (Discovery)",
        "destination": "",
        "official_url": "",
        "is_discovery": True,
        "sources": sources,
        "source_ids": [s["source_key"] for s in sources],
        "source_versions": source_versions,
        "context_text": "\n\n".join(passages),
    }


def retrieve_approved_context(record_key: str, faq_category: str = "", query_text: str = "") -> dict | None:
    """
    Retrieve ONLY approved public catalog fields from MongoDB.
    - If record_key == 'catalog:all' (or empty): Discovery mode across scholarships, programs, professors & FAQs.
    - Otherwise: Focused mode on the selected scholarship, program, or professor + related FAQs.
    """
    if not record_key or record_key == "catalog:all":
        return retrieve_discovery_context(query_text, faq_category=faq_category)

    if ":" not in record_key:
        return None
    kind, rid = record_key.split(":", 1)
    if kind not in ("scholarship", "program", "professor") or not ObjectId.is_valid(rid):
        return None

    db = get_db()
    oid = ObjectId(rid)
    sources = []
    passages = []
    destination = ""
    official_url = ""
    primary_title = ""

    if kind == "scholarship":
        doc = db.scholarships.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        meta, text = _format_scholarship_source(doc, 1)
        destination = doc.get("destination", "")
        official_url = meta["official_url"]
        primary_title = meta["title"]
        sources.append(meta)
        passages.append(text)
    elif kind == "program":
        doc = db.programs.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        meta, text = _format_program_source(doc, 1)
        destination = doc.get("country", "")
        official_url = meta["official_url"]
        primary_title = meta["title"]
        sources.append(meta)
        passages.append(text)
    else:
        doc = db.professors.find_one({"_id": oid})
        if not doc:
            return None
        meta, text = _format_professor_source(doc, 1)
        destination = doc.get("country", "")
        official_url = meta["official_url"]
        primary_title = meta["title"]
        sources.append(meta)
        passages.append(text)

    idx = 2
    # If focused on a scholarship/program and user asks about professors/RA, include matching destination professors
    q_low = (query_text or "").lower()
    if kind in ("scholarship", "program") and destination and any(
        k in q_low for k in ["professor", "prof", "ra", "ta", "lab", "research", "প্রফেসর", "রিসার্চ"]
    ):
        for pr in db.professors.find({"country": destination}).limit(2):
            pm, pt = _format_professor_source(pr, idx)
            sources.append(pm)
            passages.append(pt)
            idx += 1

    # Retrieve matching published FAQ passages
    faq_or = [{"scope_type": kind, "scope_value": rid}, {"scope_type": "general"}]
    if destination:
        faq_or.append({"scope_type": "destination", "scope_value": destination})
    faq_query = {"status": "published", "$or": faq_or}
    if faq_category and faq_category != "general":
        faq_query["category"] = {"$in": [faq_category, "general"]}

    for fdoc in db.assistant_faqs.find(faq_query).limit(3):
        ff = _public_faq_fields(fdoc)
        fid = str(fdoc["_id"])
        f_key = f"faq:{fid}"
        f_ver = f"v{ff['version']}-{_fingerprint(ff)[2:6]}"
        sources.append({
            "source_key": f_key,
            "kind": "faq",
            "id": fid,
            "title": ff["title"],
            "version": f_ver,
            "internal_url": "",
            "official_url": ff["official_url"],
            "verified_date": "",
        })
        passages.append(
            f"[SOURCE {idx}: Approved GradBridge FAQ | ID: {f_key} | Version: {f_ver}]\n"
            f"FAQ Title: {ff['title']}\nDetails: {ff['body']}"
        )
        idx += 1

    source_versions = {s["source_key"]: s["version"] for s in sources}
    return {
        "record_key": record_key,
        "record_kind": kind,
        "record_id": rid,
        "primary_title": primary_title,
        "destination": destination,
        "official_url": official_url,
        "is_discovery": False,
        "sources": sources,
        "source_ids": [s["source_key"] for s in sources],
        "source_versions": source_versions,
        "context_text": "\n\n".join(passages),
    }


def ordinary_catalog_search_fallback(query_text: str, record_key: str = "", limit: int = 6) -> list[dict]:
    """
    Ordinary MongoDB keyword fallback across scholarships, programs, and professors
    used when the daily Gemini quota is reached or Gemini is unavailable.
    """
    db = get_db()
    results = []
    seen_urls = set()

    if record_key and record_key != "catalog:all" and ":" in record_key:
        kind, rid = record_key.split(":", 1)
        if ObjectId.is_valid(rid):
            if kind == "scholarship":
                doc = db.scholarships.find_one({"_id": ObjectId(rid), "status": "published"})
                if doc:
                    url = f"/scholarships/{rid}"
                    seen_urls.add(url)
                    results.append({
                        "kind": "Scholarship",
                        "title": doc.get("title", ""),
                        "subtitle": f"{doc.get('institution', '')} · {doc.get('destination', '')}",
                        "meta": f"Funding: {doc.get('funding_coverage', 'Unknown')} · Deadline: {doc.get('deadline', 'Unknown')}",
                        "url": url,
                        "official_url": doc.get("official_url", ""),
                    })
            elif kind == "program":
                doc = db.programs.find_one({"_id": ObjectId(rid), "status": "published"})
                if doc:
                    url = f"/programs/{rid}"
                    seen_urls.add(url)
                    results.append({
                        "kind": "Program",
                        "title": doc.get("program_name", ""),
                        "subtitle": f"{doc.get('institution_name') or doc.get('institution', '')} · {doc.get('country', '')}",
                        "meta": f"Degree: {doc.get('degree_level', '')} · Intake: {doc.get('intake', 'Unknown')}",
                        "url": url,
                        "official_url": doc.get("source_url", ""),
                    })
            elif kind == "professor":
                doc = db.professors.find_one({"_id": ObjectId(rid)})
                if doc:
                    url = f"/professors/{rid}"
                    seen_urls.add(url)
                    results.append({
                        "kind": "Professor / Lab",
                        "title": doc.get("name", ""),
                        "subtitle": f"{doc.get('institution', '')} · {doc.get('country', '')}",
                        "meta": doc.get("ra_positions_label") or ("RA/TA Open" if doc.get("ra_ta_available") else doc.get("lab_name", "")),
                        "url": url,
                        "official_url": doc.get("official_url", ""),
                    })

    tokens = _extract_query_tokens(query_text)
    regex = "|".join(re.escape(t) for t in tokens[:4]) if tokens else ".*"

    for s in db.scholarships.find({
        "status": "published",
        "$or": [
            {"title": {"$regex": regex, "$options": "i"}},
            {"destination": {"$regex": regex, "$options": "i"}},
            {"funding_coverage": {"$regex": regex, "$options": "i"}},
            {"notes": {"$regex": regex, "$options": "i"}},
        ],
    }).limit(2):
        url = f"/scholarships/{str(s['_id'])}"
        if url not in seen_urls and len(results) < limit:
            seen_urls.add(url)
            results.append({
                "kind": "Scholarship",
                "title": s.get("title", ""),
                "subtitle": f"{s.get('institution', '')} · {s.get('destination', '')}",
                "meta": f"Funding: {s.get('funding_coverage', 'Unknown')} · Deadline: {s.get('deadline', 'Unknown')}",
                "url": url,
                "official_url": s.get("official_url", ""),
            })

    for p in db.programs.find({
        "status": "published",
        "$or": [
            {"program_name": {"$regex": regex, "$options": "i"}},
            {"country": {"$regex": regex, "$options": "i"}},
            {"entry_requirements": {"$regex": regex, "$options": "i"}},
        ],
    }).limit(2):
        url = f"/programs/{str(p['_id'])}"
        if url not in seen_urls and len(results) < limit:
            seen_urls.add(url)
            results.append({
                "kind": "Program",
                "title": p.get("program_name", ""),
                "subtitle": f"{p.get('institution_name') or p.get('institution', '')} · {p.get('country', '')}",
                "meta": f"Degree: {p.get('degree_level', '')} · Intake: {p.get('intake', 'Unknown')}",
                "url": url,
                "official_url": p.get("source_url", ""),
            })

    for pr in db.professors.find({
        "$or": [
            {"name": {"$regex": regex, "$options": "i"}},
            {"country": {"$regex": regex, "$options": "i"}},
            {"lab_name": {"$regex": regex, "$options": "i"}},
            {"research_areas": {"$regex": regex, "$options": "i"}},
            {"ra_positions_label": {"$regex": regex, "$options": "i"}},
        ],
    }).limit(2):
        url = f"/professors/{str(pr['_id'])}"
        if url not in seen_urls and len(results) < limit:
            seen_urls.add(url)
            results.append({
                "kind": "Professor / Lab",
                "title": pr.get("name", ""),
                "subtitle": f"{pr.get('institution', '')} · {pr.get('country', '')}",
                "meta": pr.get("ra_positions_label") or ("RA/TA Open" if pr.get("ra_ta_available") else pr.get("lab_name", "")),
                "url": url,
                "official_url": pr.get("official_url", ""),
            })

    return results[:limit]


# ---------------------------------------------------------------------------
# Personal suggestions: pick the records that fit the student's profile
# ---------------------------------------------------------------------------
PROFILE_FIELDS = [
    ("CGPA", "cgpa"),
    ("Degree level", "degree_level"),
    ("Research interests", "research_interests"),
    ("Skills", "skills"),
    ("Completed courses", "completed_courses"),
    ("IELTS score", "ielts_score"),
    ("GRE score", "gre_score"),
]


def _as_text(value) -> str:
    """Turn a list like ['AI', 'NLP'] or a plain value into one text."""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value or "").strip()


def build_profile_text(profile: dict) -> str:
    """Study details only. The name, email and documents are never included."""
    lines = []
    for label, key in PROFILE_FIELDS:
        value = _as_text(profile.get(key))
        if value:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


def _words(text: str) -> set[str]:
    """Useful words of a text, so 'AI' also matches 'Artificial Intelligence'."""
    words = set(re.findall(r"[a-z0-9+#]+", text.lower()))
    if "ai" in words:
        words |= {"artificial", "intelligence"}
    if "ml" in words:
        words |= {"machine", "learning"}
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def _number(value):
    """First number in a text: '3.80 / 4.00' -> 3.8. None if there is no number."""
    match = re.search(r"\d+(\.\d+)?", str(value or ""))
    return float(match.group()) if match else None


def _meets_minimum(student_value, required_value) -> bool:
    """False only when both numbers are known and the student's is lower."""
    student, required = _number(student_value), _number(required_value)
    return student is None or required is None or student >= required


def _still_open(deadline) -> bool:
    """Keep unknown deadlines, drop the ones that have passed."""
    text = str(deadline or "")[:10]
    return not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) or text >= today_iso()


def _public_opportunity_fields(doc: dict) -> dict:
    return {
        "title": doc.get("title", ""),
        "subject": doc.get("subject", ""),
        "degree_level": doc.get("degree_level", ""),
        "institution": doc.get("institution", ""),
        "description": doc.get("description", ""),
        "funding_info": doc.get("funding_info", ""),
        "deadline": str(doc.get("deadline") or ""),
        "official_url": doc.get("official_url", ""),
    }


def _format_opportunity_source(doc: dict, idx: int) -> tuple[dict, str]:
    rid = str(doc["_id"])
    fields = _public_opportunity_fields(doc)
    version = _fingerprint(fields)
    s_key = f"opportunity:{rid}"
    meta = {
        "source_key": s_key,
        "kind": "opportunity",
        "id": rid,
        "title": fields["title"],
        "version": version,
        "internal_url": "/opportunities",
        "official_url": fields["official_url"],
        "verified_date": "",
    }
    text = "\n".join([
        f"[SOURCE {idx}: Open RA / Research Post | ID: {s_key} | Version: {version}]",
        f"Title: {fields['title']}",
        f"Institution: {fields['institution'] or 'Not specified'}",
        f"Degree Level: {fields['degree_level']}",
        f"Subject: {fields['subject'] or 'Not specified'}",
        f"Description: {fields['description'] or 'None'}",
        f"Funding: {fields['funding_info'] or 'Not specified'}",
        f"Deadline: {fields['deadline'] or 'Unknown'}",
    ])
    return meta, text


def retrieve_profile_context(question: str, profile: dict) -> dict | None:
    """Find the scholarships, programs and RA posts that best fit the student's profile."""
    db = get_db()
    q_low = question.lower()
    tokens = _extract_query_tokens(question)

    # 1. What did the student ask for? If no type is named, suggest all three.
    want_scholarships = "scholarship" in q_low or "scholarship" in tokens
    want_programs = "program" in q_low or "প্রোগ্রাম" in q_low
    want_ra = any(t in tokens for t in ("ra", "ta", "assistantship", "professor", "professors", "supervisor"))
    if not (want_scholarships or want_programs or want_ra):
        want_scholarships = want_programs = want_ra = True
    countries = [c for c in ("usa", "canada", "australia", "germany") if c in tokens]

    # 2. Score a record: research interests count 3 points, skills and courses 1 point
    interests = _words(_as_text(profile.get("research_interests")))
    skills = _words(_as_text(profile.get("skills")) + " " + _as_text(profile.get("completed_courses")))

    def score(doc: dict, *keys: str) -> int:
        words = _words(" ".join(_as_text(doc.get(key)) for key in keys))
        return 3 * len(interests & words) + len(skills & words)

    def in_country(country: str) -> bool:
        return not countries or (country or "").lower() in countries

    picks = []  # (function that formats the record, record)

    if want_scholarships:
        docs = [
            s for s in db.scholarships.find({"status": "published"})
            if in_country(s.get("destination")) and _still_open(s.get("deadline"))
        ]
        docs.sort(key=lambda s: score(s, "title", "subject_tags", "notes"), reverse=True)
        picks += [(_format_scholarship_source, s) for s in docs[:4]]

    if want_programs:
        docs = [
            p for p in db.programs.find({"status": "published"})
            if in_country(p.get("country"))
            and _meets_minimum(profile.get("cgpa"), p.get("min_cgpa_4"))
            and _meets_minimum(profile.get("ielts_score"), p.get("ielts_min"))
        ]
        docs.sort(key=lambda p: score(p, "program_name", "subject_tags", "prerequisite_subjects"), reverse=True)
        picks += [(_format_program_source, p) for p in docs[:4]]

    if want_ra:
        posts = [o for o in db.research_opportunities.find({"status": "Open"}) if _still_open(o.get("deadline"))]
        posts.sort(key=lambda o: score(o, "title", "subject", "description"), reverse=True)
        picks += [(_format_opportunity_source, o) for o in posts[:3]]

        profs = [pr for pr in db.professors.find({"ra_ta_available": True}) if in_country(pr.get("country"))]
        profs.sort(key=lambda pr: score(pr, "research_areas", "lab_name", "ra_positions_label"), reverse=True)
        picks += [(_format_professor_source, pr) for pr in profs[:3]]

    if not picks:
        return None

    # 3. Build the same kind of result as retrieve_approved_context()
    sources, passages = [], []
    for idx, (format_source, doc) in enumerate(picks, start=1):
        meta, text = format_source(doc, idx)
        sources.append(meta)
        passages.append(text)

    return {
        "record_key": "catalog:all",
        "record_kind": "catalog",
        "record_id": "all",
        "primary_title": "Suggestions for your profile",
        "destination": "",
        "official_url": "",
        "is_discovery": True,
        "sources": sources,
        "source_ids": [s["source_key"] for s in sources],
        "source_versions": {s["source_key"]: s["version"] for s in sources},
        "context_text": "\n\n".join(passages),
    }