"""MongoDB access for Mentor SOP / CV Rubric Review.

Collections:
  review_requests          one document per submission (see create_request)
  mentor_review_settings   { mentor_id, fee_bdt, accepting }
  review_files (GridFS)    the uploaded PDF / DOCX files
"""

from bson import ObjectId
from gridfs import GridFSBucket
from gridfs.errors import NoFile

from ...db import get_db
from ...auth_utils import utcnow
from .review_constants import STATUSES, RUBRIC, MAX_TOTAL


def _col():
    return get_db().review_requests


def _bucket():
    return GridFSBucket(get_db(), bucket_name="review_files")


def _oid(value):
    return ObjectId(value) if ObjectId.is_valid(str(value)) else None


# ---------------------------------------------------------------- files

def save_file(data: bytes, filename: str, content_type: str):
    return _bucket().upload_from_stream(filename, data, metadata={"content_type": content_type})


def read_file(file_id):
    """Return (bytes, filename, content_type) or None."""
    try:
        stream = _bucket().open_download_stream(ObjectId(file_id))
    except (NoFile, Exception):
        return None
    meta = stream.metadata or {}
    return stream.read(), stream.filename, meta.get("content_type", "application/octet-stream")


def delete_file(file_id):
    try:
        _bucket().delete(ObjectId(file_id))
    except NoFile:
        pass


# ---------------------------------------------------------------- mentors

def get_mentor_settings(mentor_id) -> dict:
    doc = get_db().mentor_review_settings.find_one({"mentor_id": ObjectId(mentor_id)})
    return {"fee_bdt": int((doc or {}).get("fee_bdt", 0)), "accepting": bool((doc or {}).get("accepting", True))}


def set_mentor_settings(mentor_id, fee_bdt: int, accepting: bool):
    get_db().mentor_review_settings.update_one(
        {"mentor_id": ObjectId(mentor_id)},
        {"$set": {"fee_bdt": int(fee_bdt), "accepting": bool(accepting), "updated_at": utcnow()}},
        upsert=True,
    )


def get_available_mentors() -> list[dict]:
    """Verified, active mentors who accept reviews, with their fee."""
    mentors = list(get_db().users.find(
        {"role": "mentor", "is_verified": True, "is_active": {"$ne": False}},
        {"name": 1, "profile": 1},
    ).sort("name", 1))
    settings = {s["mentor_id"]: s for s in get_db().mentor_review_settings.find(
        {"mentor_id": {"$in": [m["_id"] for m in mentors]}})}
    out = []
    for m in mentors:
        s = settings.get(m["_id"], {})
        if s.get("accepting", True):
            m["id"] = str(m["_id"])
            m["fee_bdt"] = int(s.get("fee_bdt", 0))
            out.append(m)
    return out


def get_verified_mentor(mentor_id):
    oid = _oid(mentor_id)
    if not oid:
        return None
    return get_db().users.find_one({"_id": oid, "role": "mentor", "is_verified": True, "is_active": {"$ne": False}})


# ---------------------------------------------------------------- requests

def annotate(doc: dict) -> dict:
    if not doc:
        return doc
    doc["id"] = str(doc["_id"])
    doc["status_info"] = STATUSES.get(doc.get("status"), STATUSES["submitted"])
    scores = doc.get("scores") or {}
    doc["total"] = sum(int(scores.get(k, 0)) for k, _, _ in RUBRIC) if scores else None
    doc["total_pct"] = round(100 * doc["total"] / MAX_TOTAL) if doc["total"] is not None else None
    return doc


def create_request(*, student, mentor, doc_kind, scholarship, note, file_id, filename, content_type, size, fee_bdt):
    now = utcnow()
    status = "awaiting_payment" if fee_bdt > 0 else "submitted"
    doc = {
        "student_id": student["_id"],
        "student_name": student.get("name", ""),
        "mentor_id": mentor["_id"],
        "mentor_name": mentor.get("name", ""),
        "doc_kind": doc_kind,
        "scholarship_id": str(scholarship["_id"]) if scholarship else None,
        "scholarship_title": scholarship.get("title", "") if scholarship else "",
        "note": note,
        "file_id": file_id,
        "filename": filename,
        "content_type": content_type,
        "size": size,
        "fee_bdt": fee_bdt,
        "status": status,
        "payment": None,
        "scores": None,
        "criterion_comments": None,
        "overall_feedback": "",
        "created_at": now,
        "submitted_at": now if status == "submitted" else None,
        "started_at": None,
        "reviewed_at": None,
    }
    return str(_col().insert_one(doc).inserted_id)


def get_request(request_id):
    oid = _oid(request_id)
    return annotate(_col().find_one({"_id": oid})) if oid else None


def list_for_student(student_id):
    return [annotate(d) for d in _col().find({"student_id": ObjectId(student_id)}).sort("created_at", -1)]


def list_for_mentor(mentor_id, statuses):
    sort_field = "reviewed_at" if statuses == ["reviewed"] else "submitted_at"
    return [annotate(d) for d in _col().find(
        {"mentor_id": ObjectId(mentor_id), "status": {"$in": statuses}}).sort(sort_field, -1 if statuses == ["reviewed"] else 1)]


def count_waiting_for_mentor(mentor_id) -> int:
    return _col().count_documents({"mentor_id": ObjectId(mentor_id), "status": "submitted"})


def _transition(request_id, from_status, update):
    """Change a request only if it is still in `from_status` (atomic). Returns True if changed."""
    res = _col().update_one({"_id": ObjectId(request_id), "status": from_status}, update)
    return res.modified_count == 1


def start_review(request_id, mentor_id):
    return _col().update_one(
        {"_id": ObjectId(request_id), "mentor_id": ObjectId(mentor_id), "status": "submitted"},
        {"$set": {"status": "in_review", "started_at": utcnow()}},
    ).modified_count == 1


def save_review(request_id, mentor_id, scores, comments, feedback):
    return _col().update_one(
        {"_id": ObjectId(request_id), "mentor_id": ObjectId(mentor_id), "status": "in_review"},
        {"$set": {"status": "reviewed", "scores": scores, "criterion_comments": comments,
                  "overall_feedback": feedback, "reviewed_at": utcnow()}},
    ).modified_count == 1


def cancel_request(request_id, student_id):
    """Students may cancel before a mentor starts, but never after paying."""
    doc = _col().find_one_and_update(
        {"_id": ObjectId(request_id), "student_id": ObjectId(student_id),
         "$or": [{"status": "awaiting_payment"}, {"status": "submitted", "fee_bdt": 0}]},
        {"$set": {"status": "cancelled", "cancelled_at": utcnow()}},
    )
    if doc:
        delete_file(doc["file_id"])
        return True
    return False


# ---------------------------------------------------------------- payments

def attach_payment(request_id, payment_id, invoice):
    return _transition(request_id, "awaiting_payment", {"$set": {"payment": {
        "paymentID": payment_id, "invoice": invoice, "status": "initiated", "created_at": utcnow()}}})


def get_request_by_payment_id(payment_id):
    return annotate(_col().find_one({"payment.paymentID": payment_id}))


def mark_payment_failed(request_id, payment_id, status):
    _col().update_one(
        {"_id": ObjectId(request_id), "status": "awaiting_payment", "payment.paymentID": payment_id},
        {"$set": {"payment.status": status}},
    )


def mark_paid(request_id, payment_id, trx_id, amount):
    """Move to Submitted exactly once for this paymentID; a trxID can never be reused."""
    if _col().find_one({"payment.trxID": trx_id, "_id": {"$ne": ObjectId(request_id)}}):
        return False
    now = utcnow()
    return _col().update_one(
        {"_id": ObjectId(request_id), "status": "awaiting_payment", "payment.paymentID": payment_id},
        {"$set": {"status": "submitted", "submitted_at": now, "payment.status": "completed",
                  "payment.trxID": trx_id, "payment.amount": amount, "payment.paid_at": now}},
    ).modified_count == 1
