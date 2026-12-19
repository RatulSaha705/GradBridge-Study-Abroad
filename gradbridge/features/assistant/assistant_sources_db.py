import hashlib
import json
import re
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow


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
    """Return all approved/published scholarships and programs for the assistant dropdown."""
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
    }


def get_source_current_version(source_key: str) -> str | None:
    """
    Compute the live version tag for a source_key like:
      'scholarship:<oid>', 'program:<oid>', or 'faq:<oid>'.
    Returns None if the source was unpublished or deleted.
    """
    if ":" not in source_key:
        return None
    kind, sid = source_key.split(":", 1)
    if not ObjectId.is_valid(sid):
        return None
    db = get_db()
    oid = ObjectId(sid)

    if kind == "scholarship":
        doc = db.scholarships.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        return _fingerprint(_public_scholarship_fields(doc))

    if kind == "program":
        doc = db.programs.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        return _fingerprint(_public_program_fields(doc))

    if kind == "faq":
        doc = db.assistant_faqs.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        return f"v{doc.get('version', 1)}-{_fingerprint(_public_faq_fields(doc))[2:6]}"

    return None


def retrieve_approved_context(record_key: str, faq_category: str = "") -> dict | None:
    """
    Retrieve ONLY approved public catalog fields for the chosen scholarship/program
    plus matching published FAQ passages from MongoDB.
    Returns None if the chosen record is missing or not published.
    """
    if not record_key or ":" not in record_key:
        return None
    kind, rid = record_key.split(":", 1)
    if kind not in ("scholarship", "program") or not ObjectId.is_valid(rid):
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
        fields = _public_scholarship_fields(doc)
        version = _fingerprint(fields)
        destination = fields["destination"]
        official_url = fields["official_url"]
        primary_title = fields["title"]
        s_key = f"scholarship:{rid}"
        sources.append({
            "source_key": s_key,
            "kind": "scholarship",
            "id": rid,
            "title": primary_title,
            "version": version,
            "internal_url": f"/scholarships/{rid}",
            "official_url": official_url,
            "verified_date": fields["last_verification_date"],
        })
        lines = [
            f"[SOURCE 1: Published Scholarship Record | ID: {s_key} | Version: {version}]",
            f"Title: {fields['title']}",
            f"Institution / Funder: {fields['institution']}",
            f"Destination: {fields['destination']}",
            f"Degree Level: {fields['degree_level']}",
            f"Intake: {fields['intake']}",
            f"Subject Areas: {', '.join(fields['subject_tags']) or 'Not specified'}",
            f"Funding Coverage: {fields['funding_coverage']}",
            f"Nationality / Eligibility Restrictions: {fields['nationality_restrictions']}",
            f"Deadline: {fields['deadline']} ({fields['deadline_timezone'] or 'timezone not specified'})",
            f"Official Application URL: {fields['official_url']}",
            f"Last Verified Date: {fields['last_verification_date']}",
            f"Published Notes: {fields['notes'] or 'None'}",
        ]
        passages.append("\n".join(lines))

    else:
        doc = db.programs.find_one({"_id": oid, "status": "published"})
        if not doc:
            return None
        fields = _public_program_fields(doc)
        version = _fingerprint(fields)
        destination = fields["country"]
        official_url = fields["source_url"]
        primary_title = f"{fields['program_name']} — {fields['institution_name']}"
        s_key = f"program:{rid}"
        sources.append({
            "source_key": s_key,
            "kind": "program",
            "id": rid,
            "title": primary_title,
            "version": version,
            "internal_url": f"/programs/{rid}",
            "official_url": official_url,
            "verified_date": fields["last_verification_date"],
        })
        tuition_str = (
            f"{fields['tuition_amount']} {fields['tuition_currency']} ({fields['tuition_period']})"
            if str(fields["tuition_amount"]).strip() != ""
            else "Not published / Unknown"
        )
        lines = [
            f"[SOURCE 1: Published Program Record | ID: {s_key} | Version: {version}]",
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
            f"Test Validity (years): {fields['test_validity_years'] or 'Not specified'}",
            f"Prerequisite Subjects: {fields['prerequisite_subjects'] or 'Not specified'}",
            f"Published Tuition: {tuition_str}",
            f"Entry Requirements Summary: {fields['entry_requirements'] or 'None'}",
            f"Official Program URL: {fields['source_url']}",
            f"Last Verified Date: {fields['last_verification_date']}",
        ]
        passages.append("\n".join(lines))

    # Retrieve matching published FAQ passages (record-specific, destination, or general)
    faq_or = [
        {"scope_type": kind, "scope_value": rid},
        {"scope_type": "general"},
    ]
    if destination:
        faq_or.append({"scope_type": "destination", "scope_value": destination})

    faq_query = {"status": "published", "$or": faq_or}
    if faq_category:
        faq_query["category"] = {"$in": [faq_category, "general"]}

    faqs = list(db.assistant_faqs.find(faq_query).limit(3))
    for idx, fdoc in enumerate(faqs, start=2):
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
            f"FAQ Title: {ff['title']}\n"
            f"Details: {ff['body']}"
        )

    source_versions = {s["source_key"]: s["version"] for s in sources}
    return {
        "record_key": record_key,
        "record_kind": kind,
        "record_id": rid,
        "primary_title": primary_title,
        "destination": destination,
        "official_url": official_url,
        "sources": sources,
        "source_ids": [s["source_key"] for s in sources],
        "source_versions": source_versions,
        "context_text": "\n\n".join(passages),
    }


def ordinary_catalog_search_fallback(query_text: str, record_key: str = "", limit: int = 4) -> list[dict]:
    """
    Ordinary MongoDB keyword fallback used when the daily Gemini quota is reached
    or when the external Gemini API is temporarily unavailable.
    """
    db = get_db()
    results = []

    # Always include the selected record first if valid
    if record_key and ":" in record_key:
        kind, rid = record_key.split(":", 1)
        if ObjectId.is_valid(rid):
            if kind == "scholarship":
                doc = db.scholarships.find_one({"_id": ObjectId(rid), "status": "published"})
                if doc:
                    results.append({
                        "kind": "Scholarship",
                        "title": doc.get("title", ""),
                        "subtitle": f"{doc.get('institution', '')} · {doc.get('destination', '')}",
                        "meta": f"Funding: {doc.get('funding_coverage', 'Unknown')} · Deadline: {doc.get('deadline', 'Unknown')}",
                        "url": f"/scholarships/{rid}",
                        "official_url": doc.get("official_url", ""),
                    })
            elif kind == "program":
                doc = db.programs.find_one({"_id": ObjectId(rid), "status": "published"})
                if doc:
                    results.append({
                        "kind": "Program",
                        "title": doc.get("program_name", ""),
                        "subtitle": f"{doc.get('institution_name') or doc.get('institution', '')} · {doc.get('country', '')}",
                        "meta": f"Degree: {doc.get('degree_level', '')} · Intake: {doc.get('intake', 'Unknown')}",
                        "url": f"/programs/{rid}",
                        "official_url": doc.get("source_url", ""),
                    })

    # Keyword match additional published scholarships & programs
    tokens = [t for t in re.findall(r"[A-Za-z0-9]{3,}", query_text or "") if t.lower() not in {"what", "the", "for", "this", "are", "and", "how", "does", "with"}]
    if tokens and len(results) < limit:
        regex = "|".join(re.escape(t) for t in tokens[:4])
        seen_urls = {r["url"] for r in results}

        for s in db.scholarships.find({
            "status": "published",
            "$or": [
                {"title": {"$regex": regex, "$options": "i"}},
                {"destination": {"$regex": regex, "$options": "i"}},
                {"funding_coverage": {"$regex": regex, "$options": "i"}},
                {"notes": {"$regex": regex, "$options": "i"}},
            ],
        }).limit(limit):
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
        }).limit(limit):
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

    return results[:limit]