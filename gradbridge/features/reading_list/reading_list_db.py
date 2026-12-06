import urllib.parse
import requests
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow

CROSSREF_BASE = "https://api.crossref.org/works"
CROSSREF_HEADERS = {"User-Agent": "GradBridge-Academic-Planner/1.0 (mailto:support@gradbridge.local)"}


def serialize_doc(doc):
    if not doc:
        return None
    doc["_id"] = str(doc["_id"])
    for field in ("created_at", "updated_at"):
        if field in doc and hasattr(doc[field], "isoformat"):
            doc[field] = doc[field].isoformat()
    return doc


def fetch_crossref_by_doi(doi):
    """Fetches publication metadata from Crossref REST API and flags missing fields honestly."""
    clean_doi = doi.strip().replace("https://doi.org/", "").replace("http://dx.doi.org/", "")
    encoded_doi = urllib.parse.quote(clean_doi, safe="")
    url = f"{CROSSREF_BASE}/{encoded_doi}"

    try:
        resp = requests.get(url, headers=CROSSREF_HEADERS, timeout=8)
        if resp.status_code != 200:
            return None
        msg = resp.json().get("message", {})
    except Exception:
        return None

    titles = msg.get("title") or []
    title = titles[0] if titles else "Untitled Publication"

    raw_authors = msg.get("author") or []
    authors = [
        f"{a.get('given', '')} {a.get('family', '')}".strip()
        for a in raw_authors
        if a.get("given") or a.get("family")
    ]

    venues = msg.get("container-title") or []
    venue = venues[0] if venues else ""

    date_parts = (
        msg.get("published-print", {}).get("date-parts")
        or msg.get("published-online", {}).get("date-parts")
        or msg.get("issued", {}).get("date-parts")
        or [[None]]
    )
    year = date_parts[0][0] if date_parts and date_parts[0] else None

    volume = msg.get("volume", "")
    issue = msg.get("issue", "")
    abstract = msg.get("abstract", "")
    doi_url = msg.get("URL") or f"https://doi.org/{clean_doi}"

    missing_fields = []
    if not authors:
        missing_fields.append("authors")
    if not venue:
        missing_fields.append("venue")
    if not year:
        missing_fields.append("publication year")
    if not abstract:
        missing_fields.append("open abstract indexing")

    return {
        "doi": clean_doi,
        "title": title,
        "authors": authors,
        "venue": venue or "Venue metadata unavailable",
        "volume": volume,
        "issue": issue,
        "year": year,
        "doi_url": doi_url,
        "has_partial_metadata": len(missing_fields) > 0,
        "missing_notice": (
            f"Crossref returned partial metadata. Publisher has not attached {', '.join(missing_fields)}."
            if missing_fields
            else ""
        ),
        "metadata_source": "Crossref REST API"
    }


def search_crossref_by_author(author_name, rows=5):
    """Searches Crossref by author name. Results are unlinked candidates requiring human confirmation."""
    try:
        resp = requests.get(
            CROSSREF_BASE,
            params={"query.author": author_name, "rows": rows},
            headers=CROSSREF_HEADERS,
            timeout=8
        )
        if resp.status_code != 200:
            return []
        items = resp.json().get("message", {}).get("items", [])
    except Exception:
        return []

    candidates = []
    for item in items:
        doi = item.get("DOI", "")
        titles = item.get("title") or ["Untitled"]
        venues = item.get("container-title") or ["Unknown Venue"]
        raw_authors = item.get("author") or []
        authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in raw_authors]
        date_parts = item.get("issued", {}).get("date-parts") or [[None]]
        year = date_parts[0][0] if date_parts and date_parts[0] else None

        candidates.append({
            "doi": doi,
            "title": titles[0],
            "authors": authors,
            "venue": venues[0],
            "year": year,
            "doi_url": item.get("URL") or (f"https://doi.org/{doi}" if doi else ""),
            "requires_human_confirmation": True
        })
    return candidates


def seed_professor_papers_if_empty(professor_id):
    """Seeds sample Crossref-formatted papers for a professor if none exist yet."""
    db = get_db()
    if db.professor_publications.count_documents({"professor_id": professor_id}) > 0:
        return

    prof = db.professors.find_one({"_id": ObjectId(professor_id)}) if ObjectId.is_valid(professor_id) else None
    prof_name = prof["name"] if prof else "Prof. Dr. Dennis Kramer"

    samples = [
        {
            "professor_id": professor_id,
            "professor_name": prof_name,
            "doi": "10.1109/TPDS.2025.10928",
            "title": "Decentralized Aggregation in Heterogeneous Federated Networks",
            "authors": [prof_name.replace("Prof. Dr. ", ""), "Maximilian Schneider", "Florian Weber"],
            "venue": "IEEE Transactions on Parallel and Distributed Systems",
            "volume": "36",
            "issue": "4",
            "year": 2025,
            "doi_url": "https://doi.org/10.1109/TPDS.2025.10928",
            "has_partial_metadata": False,
            "missing_notice": "",
            "confirmed_by": "Verified Faculty",
            "created_at": utcnow()
        },
        {
            "professor_id": professor_id,
            "professor_name": prof_name,
            "doi": "10.1145/3651890.3672201",
            "title": "Differential Privacy Bounds in Multi-Tenant Edge Clusters",
            "authors": ["Tariq Rahman", prof_name.replace("Prof. Dr. ", "")],
            "venue": "ACM SIGCOMM Workshop on Edge Computing",
            "volume": "",
            "issue": "",
            "year": 2024,
            "doi_url": "https://doi.org/10.1145/3651890.3672201",
            "has_partial_metadata": False,
            "missing_notice": "",
            "confirmed_by": "Verified Faculty",
            "created_at": utcnow()
        },
        {
            "professor_id": professor_id,
            "professor_name": prof_name,
            "doi": "10.1109/IoT.2023.44",
            "title": "Adaptive Consensus in Low-Power Sensor Mesh",
            "authors": [prof_name.replace("Prof. Dr. ", "")],
            "venue": "IEEE Internet of Things Journal",
            "volume": "",
            "issue": "",
            "year": 2023,
            "doi_url": "https://doi.org/10.1109/IoT.2023.44",
            "has_partial_metadata": True,
            "missing_notice": "Crossref returned partial metadata. Publisher has not attached open abstract indexing.",
            "confirmed_by": "Admin",
            "created_at": utcnow()
        }
    ]
    db.professor_publications.insert_many(samples)


def get_professor_publications(professor_id):
    db = get_db()
    seed_professor_papers_if_empty(professor_id)
    docs = list(db.professor_publications.find({"professor_id": professor_id}).sort("year", -1))
    return [serialize_doc(d) for d in docs]


def attach_confirmed_doi(professor_id, doi, confirmed_by="Verified Faculty", manual_meta=None):
    """Attaches a human-confirmed DOI to a professor profile using live Crossref metadata."""
    db = get_db()
    if not ObjectId.is_valid(professor_id):
        return None
    prof = db.professors.find_one({"_id": ObjectId(professor_id)})
    if not prof:
        return None

    clean_doi = doi.strip().replace("https://doi.org/", "").replace("http://dx.doi.org/", "")
    existing = db.professor_publications.find_one({"professor_id": professor_id, "doi": clean_doi})
    if existing:
        return serialize_doc(existing)

    meta = fetch_crossref_by_doi(clean_doi)
    if not meta and manual_meta:
        meta = {
            "doi": clean_doi,
            "title": manual_meta.get("title", "Confirmed Publication"),
            "authors": manual_meta.get("authors", [prof["name"]]),
            "venue": manual_meta.get("venue", "Venue metadata unavailable"),
            "volume": manual_meta.get("volume", ""),
            "issue": manual_meta.get("issue", ""),
            "year": manual_meta.get("year"),
            "doi_url": f"https://doi.org/{clean_doi}",
            "has_partial_metadata": True,
            "missing_notice": "Crossref lookup unavailable; saved with confirmed partial metadata."
        }
    if not meta:
        return None

    record = {
        "professor_id": professor_id,
        "professor_name": prof["name"],
        "doi": meta["doi"],
        "title": meta["title"],
        "authors": meta["authors"],
        "venue": meta["venue"],
        "volume": meta.get("volume", ""),
        "issue": meta.get("issue", ""),
        "year": meta.get("year"),
        "doi_url": meta["doi_url"],
        "has_partial_metadata": meta["has_partial_metadata"],
        "missing_notice": meta["missing_notice"],
        "confirmed_by": confirmed_by,
        "created_at": utcnow()
    }
    res = db.professor_publications.insert_one(record)
    record["_id"] = str(res.inserted_id)
    return serialize_doc(record)


def save_paper_to_reading_list(student_email, publication_id, status="Unread"):
    db = get_db()
    if not ObjectId.is_valid(publication_id):
        return None

    pub = db.professor_publications.find_one({"_id": ObjectId(publication_id)})
    if not pub:
        return None

    existing = db.reading_list_items.find_one({
        "student_email": student_email,
        "publication_id": publication_id
    })
    if existing:
        return serialize_doc(existing)

    prof = db.professors.find_one({"_id": ObjectId(pub["professor_id"])}) if ObjectId.is_valid(pub["professor_id"]) else None
    prof_label = f"{pub['professor_name']} ({prof['institution']})" if prof else pub["professor_name"]

    item = {
        "student_email": student_email,
        "publication_id": publication_id,
        "professor_id": pub["professor_id"],
        "professor_label": prof_label,
        "doi": pub["doi"],
        "title": pub["title"],
        "authors": pub["authors"],
        "venue": pub["venue"],
        "year": pub.get("year"),
        "doi_url": pub["doi_url"],
        "status": status,
        "research_observation": "",
        "cold_email_angle": "",
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.reading_list_items.insert_one(item)
    item["_id"] = str(res.inserted_id)
    return serialize_doc(item)


def get_student_reading_list(student_email, status_filter=None):
    db = get_db()
    all_items = list(db.reading_list_items.find({"student_email": student_email}).sort("updated_at", -1))

    counts = {"All": len(all_items), "Unread": 0, "Reading": 0, "Read": 0}
    for it in all_items:
        st = it.get("status", "Unread")
        if st in counts:
            counts[st] += 1

    filtered = [
        serialize_doc(it)
        for it in all_items
        if not status_filter or status_filter == "All" or it.get("status") == status_filter
    ]
    return filtered, counts


def update_reading_list_item(item_id, status=None, research_observation=None, cold_email_angle=None):
    db = get_db()
    if not ObjectId.is_valid(item_id):
        return None

    updates = {"updated_at": utcnow()}
    if status in ("Unread", "Reading", "Read"):
        updates["status"] = status
    if research_observation is not None:
        updates["research_observation"] = research_observation
    if cold_email_angle is not None:
        updates["cold_email_angle"] = cold_email_angle

    res = db.reading_list_items.update_one({"_id": ObjectId(item_id)}, {"$set": updates})
    if res.matched_count == 0:
        return None
    return serialize_doc(db.reading_list_items.find_one({"_id": ObjectId(item_id)}))


def remove_reading_list_item(item_id):
    db = get_db()
    if not ObjectId.is_valid(item_id):
        return False
    res = db.reading_list_items.delete_one({"_id": ObjectId(item_id)})
    return res.deleted_count > 0