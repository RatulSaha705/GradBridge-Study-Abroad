from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow


def seed_sample_professors():
    """Seeds initial professors matching the GradBridge Figma Directory if empty."""
    db = get_db()
    if db.professors.count_documents({}) > 0:
        return

    samples = [
        {
            "initials": "DK",
            "name": "Prof. Dr. Dennis Kramer",
            "title": "Chair of Distributed Computing & Edge Intelligence",
            "country": "Germany",
            "institution": "Technical University of Munich (TUM)",
            "department": "Department of Informatics",
            "research_areas": ["Distributed Systems", "Federated Aggregation", "Differential Privacy", "Edge Mesh"],
            "lab_name": "Distributed Computing & Edge Intelligence Lab",
            "ra_ta_available": True,
            "ra_positions_label": "2 RA Positions (Fall 2027)",
            "has_ongoing_grants": True,
            "ongoing_grants": ["DFG Distributed Edge Intelligence Grant (€480,000)"],
            "verification_status": "Verified Faculty",
            "contact_email": "dennis.kramer@tum.de",
            "official_url": "https://www.cit.tum.de",
            "created_at": utcnow()
        },
        {
            "initials": "EW",
            "name": "Dr. Elena Watson",
            "title": "Associate Professor, Computer Science",
            "country": "Canada",
            "institution": "University of Waterloo",
            "department": "Cheriton School of Computer Science",
            "research_areas": ["Machine Learning", "Algorithms & Data Structures", "Graph Neural Nets", "Memory Bounds"],
            "lab_name": "Waterloo Scalable Graph & ML Group",
            "ra_ta_available": False,
            "ra_positions_label": "",
            "has_ongoing_grants": True,
            "ongoing_grants": ["NSERC Discovery Grant ($240,000 CAD)"],
            "verification_status": "Directory Sourced",
            "contact_email": "elena.watson@uwaterloo.ca",
            "official_url": "https://cs.uwaterloo.ca",
            "created_at": utcnow()
        },
        {
            "initials": "SJ",
            "name": "Prof. Sarah Jenkins",
            "title": "Professor of Computer Science & Security",
            "country": "USA",
            "institution": "Massachusetts Institute of Technology (MIT)",
            "department": "EECS / CSAIL",
            "research_areas": ["Privacy / Security", "Cloud Computing", "Distributed Systems"],
            "lab_name": "CSAIL Resilient Cloud Group",
            "ra_ta_available": True,
            "ra_positions_label": "1 RA Position (Fall 2027)",
            "has_ongoing_grants": True,
            "ongoing_grants": ["NSF Secure & Trustworthy Cyberspace ($650,000)"],
            "verification_status": "Verified Faculty",
            "contact_email": "s.jenkins@mit.edu",
            "official_url": "https://www.csail.mit.edu",
            "created_at": utcnow()
        },
        {
            "initials": "DC",
            "name": "Dr. David Chen",
            "title": "Senior Lecturer in Cyber Security",
            "country": "Australia",
            "institution": "University of Adelaide",
            "department": "School of Computer and Mathematical Sciences",
            "research_areas": ["Privacy / Security", "Machine Learning"],
            "lab_name": "Adelaide Cyber & Trust Lab",
            "ra_ta_available": True,
            "ra_positions_label": "1 PhD / RA Opening (2027)",
            "has_ongoing_grants": True,
            "ongoing_grants": ["ARC Discovery Project ($420,000 AUD)"],
            "verification_status": "Verified Faculty",
            "contact_email": "david.chen@adelaide.edu.au",
            "official_url": "https://www.adelaide.edu.au",
            "created_at": utcnow()
        }
    ]
    db.professors.insert_many(samples)


def serialize_doc(doc):
    if not doc:
        return None
    doc["_id"] = str(doc["_id"])
    for dt_field in ("created_at", "updated_at"):
        if dt_field in doc and hasattr(doc[dt_field], "isoformat"):
            doc[dt_field] = doc[dt_field].isoformat()
    return doc


def search_professors(
    search_query=None,
    country=None,
    institution=None,
    department=None,
    research_domain=None,
    ra_ta_available=None,
    has_ongoing_grants=None,
    sort_by="ra_first"
):
    db = get_db()
    seed_sample_professors()

    query = {}
    if search_query:
        query["$or"] = [
            {"name": {"$regex": search_query, "$options": "i"}},
            {"institution": {"$regex": search_query, "$options": "i"}},
            {"research_areas": {"$regex": search_query, "$options": "i"}},
            {"lab_name": {"$regex": search_query, "$options": "i"}}
        ]
    if country:
        query["country"] = {"$regex": country, "$options": "i"}
    if institution:
        query["institution"] = {"$regex": institution, "$options": "i"}
    if department:
        query["department"] = {"$regex": department, "$options": "i"}
    if research_domain:
        query["research_areas"] = {"$regex": research_domain, "$options": "i"}
    if ra_ta_available is not None:
        query["ra_ta_available"] = ra_ta_available
    if has_ongoing_grants is not None:
        query["has_ongoing_grants"] = has_ongoing_grants

    sort_order = [("ra_ta_available", -1), ("name", 1)] if sort_by == "ra_first" else [("name", 1)]
    results = list(db.professors.find(query).sort(sort_order))
    return [serialize_doc(p) for p in results]


def get_professor_by_id(prof_id):
    db = get_db()
    if not ObjectId.is_valid(prof_id):
        return None
    return serialize_doc(db.professors.find_one({"_id": ObjectId(prof_id)}))


def create_professor_record(data):
    db = get_db()
    name = data.get("name", "").strip()
    parts = [p[0].upper() for p in name.replace("Prof.", "").replace("Dr.", "").split() if p]
    initials = "".join(parts[:2]) or "PR"

    record = {
        "initials": data.get("initials", initials),
        "name": name,
        "title": data.get("title", "Faculty Member").strip(),
        "country": data.get("country", "").strip(),
        "institution": data.get("institution", "").strip(),
        "department": data.get("department", "").strip(),
        "research_areas": data.get("research_areas", []),
        "lab_name": data.get("lab_name", "").strip(),
        "ra_ta_available": bool(data.get("ra_ta_available", False)),
        "ra_positions_label": data.get("ra_positions_label", "").strip(),
        "has_ongoing_grants": bool(data.get("has_ongoing_grants", False)),
        "ongoing_grants": data.get("ongoing_grants", []),
        "verification_status": data.get("verification_status", "Verified Faculty"),
        "contact_email": data.get("contact_email", "").strip(),
        "official_url": data.get("official_url", "").strip(),
        "created_at": utcnow()
    }
    res = db.professors.insert_one(record)
    record["_id"] = str(res.inserted_id)
    record["created_at"] = record["created_at"].isoformat()
    return record


def upsert_pipeline_state(student_email, professor_id, stage="Shortlisted", outreach_objective=""):
    db = get_db()
    if not ObjectId.is_valid(professor_id):
        return None

    prof = db.professors.find_one({"_id": ObjectId(professor_id)})
    if not prof:
        return None

    existing = db.professor_pipelines.find_one({
        "student_email": student_email,
        "professor_id": professor_id
    })

    if existing:
        db.professor_pipelines.update_one(
            {"_id": existing["_id"]},
            {
                "$set": {
                    "stage": stage,
                    "outreach_objective": outreach_objective,
                    "updated_at": utcnow()
                }
            }
        )
        return serialize_doc(db.professor_pipelines.find_one({"_id": existing["_id"]}))

    item = {
        "student_email": student_email,
        "professor_id": professor_id,
        "professor_name": prof["name"],
        "institution": prof["institution"],
        "country": prof["country"],
        "stage": stage,
        "outreach_objective": outreach_objective,
        "created_at": utcnow(),
        "updated_at": utcnow()
    }
    res = db.professor_pipelines.insert_one(item)
    item["_id"] = str(res.inserted_id)
    return serialize_doc(item)


def get_student_pipeline_map(student_email):
    """Returns dict mapping professor_id -> pipeline document for quick UI rendering."""
    db = get_db()
    items = list(db.professor_pipelines.find({"student_email": student_email}))
    return {item["professor_id"]: serialize_doc(item) for item in items}


def get_student_pipeline_list(student_email, stage=None):
    db = get_db()
    query = {"student_email": student_email}
    if stage:
        query["stage"] = stage
    items = list(db.professor_pipelines.find(query).sort("updated_at", -1))
    return [serialize_doc(i) for i in items]


def update_pipeline_by_id(bookmark_id, stage, outreach_objective=None):
    db = get_db()
    if not ObjectId.is_valid(bookmark_id):
        return None
    updates = {"stage": stage, "updated_at": utcnow()}
    if outreach_objective is not None:
        updates["outreach_objective"] = outreach_objective

    res = db.professor_pipelines.update_one({"_id": ObjectId(bookmark_id)}, {"$set": updates})
    if res.matched_count == 0:
        return None
    return serialize_doc(db.professor_pipelines.find_one({"_id": ObjectId(bookmark_id)}))


def delete_pipeline_by_id(bookmark_id):
    db = get_db()
    if not ObjectId.is_valid(bookmark_id):
        return False
    res = db.professor_pipelines.delete_one({"_id": ObjectId(bookmark_id)})
    return res.deleted_count > 0