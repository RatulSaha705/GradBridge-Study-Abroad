"""MongoDB access for AI-drafted documents (collection: sop_documents).

Document shape:
{ student_id: ObjectId, doc_type: "sop|lom|cv", title, scholarship_id: str|None,
  scholarship_title, inputs: {...}, versions: [{no, text, source: "ai"|"manual", note, created_at}],
  current_version: int, created_at, updated_at }
"""

from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .sop_constants import MAX_VERSIONS, MAX_DOC_CHARS


def _col():
    return get_db().sop_documents


def _oid(value):
    return ObjectId(value) if ObjectId.is_valid(str(value)) else None


def annotate(doc: dict) -> dict:
    """Add template-friendly fields: id, current text, word count."""
    if not doc:
        return doc
    doc["id"] = str(doc["_id"])
    current = next((v for v in doc.get("versions", []) if v["no"] == doc.get("current_version")), None)
    doc["current_text"] = current["text"] if current else ""
    doc["word_count"] = len(doc["current_text"].split())
    return doc


def create_document(student_id, doc_type, title, scholarship_id, scholarship_title, inputs, text):
    now = utcnow()
    result = _col().insert_one({
        "student_id": ObjectId(student_id),
        "doc_type": doc_type,
        "title": title,
        "scholarship_id": scholarship_id,
        "scholarship_title": scholarship_title,
        "inputs": inputs,
        "versions": [{"no": 1, "text": text[:MAX_DOC_CHARS], "source": "ai", "note": "First AI draft", "created_at": now}],
        "current_version": 1,
        "created_at": now,
        "updated_at": now,
    })
    return str(result.inserted_id)


def get_documents_for_student(student_id):
    docs = _col().find({"student_id": ObjectId(student_id)}).sort("updated_at", -1)
    return [annotate(d) for d in docs]


def get_document_for_student(doc_id, student_id):
    """Return the document only if it belongs to this student (else None)."""
    oid = _oid(doc_id)
    if not oid:
        return None
    return annotate(_col().find_one({"_id": oid, "student_id": ObjectId(student_id)}))


def add_version(doc_id, student_id, text, source, note=""):
    """Append a new version and make it current. Returns the new version number."""
    doc = _col().find_one({"_id": ObjectId(doc_id), "student_id": ObjectId(student_id)}, {"versions.no": 1})
    if not doc:
        return None
    next_no = max((v["no"] for v in doc.get("versions", [])), default=0) + 1
    now = utcnow()
    _col().update_one(
        {"_id": ObjectId(doc_id), "student_id": ObjectId(student_id)},
        {
            "$push": {"versions": {"$each": [{
                "no": next_no, "text": text[:MAX_DOC_CHARS], "source": source,
                "note": note[:120], "created_at": now,
            }], "$slice": -MAX_VERSIONS}},
            "$set": {"current_version": next_no, "updated_at": now},
        },
    )
    return next_no


def set_current_version(doc_id, student_id, version_no):
    res = _col().update_one(
        {"_id": ObjectId(doc_id), "student_id": ObjectId(student_id), "versions.no": version_no},
        {"$set": {"current_version": version_no, "updated_at": utcnow()}},
    )
    return res.modified_count > 0 or res.matched_count > 0


def rename_document(doc_id, student_id, title):
    _col().update_one(
        {"_id": ObjectId(doc_id), "student_id": ObjectId(student_id)},
        {"$set": {"title": title, "updated_at": utcnow()}},
    )


def delete_document(doc_id, student_id):
    res = _col().delete_one({"_id": ObjectId(doc_id), "student_id": ObjectId(student_id)})
    return res.deleted_count > 0
