import hashlib
import json
from bson import ObjectId
from pymongo import ReturnDocument
from ...db import get_db
from ...auth_utils import utcnow
from .assistant_constants import DAILY_REQUEST_LIMIT, normalize_question
from .assistant_sources_db import get_source_current_version


def _today_key() -> str:
    return utcnow().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Saved Assistant Sessions (Create / Rename / Delete / List)
# ---------------------------------------------------------------------------
def create_session(student_id: str, title: str = "New scholarship session") -> dict:
    now = utcnow()
    doc = {
        "student_id": student_id,
        "title": (title or "New scholarship session").strip()[:80],
        "answer_count": 0,
        "created_at": now,
        "updated_at": now,
    }
    res = get_db().assistant_sessions.insert_one(doc)
    doc["_id"] = res.inserted_id
    doc["_id_str"] = str(res.inserted_id)
    doc["has_stale"] = False
    return doc


def list_student_sessions(student_id: str) -> list[dict]:
    db = get_db()
    sessions = list(
        db.assistant_sessions.find({"student_id": student_id}).sort("updated_at", -1)
    )
    # Preload live version cache per request to check staleness efficiently
    live_versions: dict[str, str | None] = {}
    for s in sessions:
        sid = str(s["_id"])
        s["_id_str"] = sid
        msgs = list(
            db.assistant_messages.find(
                {"session_id": sid, "student_id": student_id},
                {"source_versions": 1},
            )
        )
        s["answer_count"] = len(msgs)
        has_stale = False
        for m in msgs:
            for src_key, saved_ver in (m.get("source_versions") or {}).items():
                if src_key not in live_versions:
                    live_versions[src_key] = get_source_current_version(src_key)
                if live_versions[src_key] != saved_ver:
                    has_stale = True
                    break
            if has_stale:
                break
        s["has_stale"] = has_stale
    return sessions


def get_session_for_student(session_id: str, student_id: str) -> dict | None:
    if not ObjectId.is_valid(session_id):
        return None
    doc = get_db().assistant_sessions.find_one({
        "_id": ObjectId(session_id),
        "student_id": student_id,
    })
    if doc:
        doc["_id_str"] = str(doc["_id"])
    return doc


def rename_session(session_id: str, student_id: str, new_title: str) -> bool:
    clean = (new_title or "").strip()[:80]
    if not clean or not ObjectId.is_valid(session_id):
        return False
    res = get_db().assistant_sessions.update_one(
        {"_id": ObjectId(session_id), "student_id": student_id},
        {"$set": {"title": clean, "updated_at": utcnow()}},
    )
    return res.matched_count > 0


def delete_session(session_id: str, student_id: str) -> bool:
    if not ObjectId.is_valid(session_id):
        return False
    db = get_db()
    res = db.assistant_sessions.delete_one({
        "_id": ObjectId(session_id),
        "student_id": student_id,
    })
    if res.deleted_count > 0:
        db.assistant_messages.delete_many({
            "session_id": session_id,
            "student_id": student_id,
        })
        return True
    return False


# ---------------------------------------------------------------------------
# Saved Messages + Live Stale Detection
# ---------------------------------------------------------------------------
def save_assistant_message(
    session_id: str,
    student_id: str,
    record_key: str,
    record_title: str,
    template_key: str,
    language: str,
    question: str,
    answer_text: str,
    sources: list[dict],
    source_ids: list[str],
    source_versions: dict,
    is_insufficient: bool = False,
    from_cache: bool = False,
) -> dict:
    now = utcnow()
    doc = {
        "session_id": session_id,
        "student_id": student_id,
        "record_key": record_key,
        "record_title": record_title,
        "template_key": template_key,
        "language": language,
        "question": question,
        "answer_text": answer_text,
        "sources": sources,
        "source_ids": source_ids,
        "source_versions": source_versions,
        "is_insufficient": is_insufficient,
        "from_cache": from_cache,
        "generated_at": now,
    }
    db = get_db()
    res = db.assistant_messages.insert_one(doc)
    doc["_id"] = res.inserted_id
    doc["_id_str"] = str(res.inserted_id)

    # Auto-title brand-new sessions after their first question
    session = get_session_for_student(session_id, student_id)
    session_updates = {"updated_at": now}
    if session and session.get("title") == "New scholarship session" and record_title:
        session_updates["title"] = record_title[:60]

    db.assistant_sessions.update_one(
        {"_id": ObjectId(session_id), "student_id": student_id},
        {"$set": session_updates, "$inc": {"answer_count": 1}},
    )
    return doc


def get_session_messages_with_staleness(session_id: str, student_id: str) -> list[dict]:
    msgs = list(
        get_db().assistant_messages.find({
            "session_id": session_id,
            "student_id": student_id,
        }).sort("generated_at", 1)
    )
    live_cache: dict[str, str | None] = {}
    for m in msgs:
        m["_id_str"] = str(m["_id"])
        stale_changes = []
        for src_key, saved_ver in (m.get("source_versions") or {}).items():
            if src_key not in live_cache:
                live_cache[src_key] = get_source_current_version(src_key)
            current_ver = live_cache[src_key]
            if current_ver != saved_ver:
                stale_changes.append({
                    "source_key": src_key,
                    "old_version": saved_ver,
                    "new_version": current_ver or "unpublished",
                })
        m["is_stale"] = len(stale_changes) > 0
        m["stale_changes"] = stale_changes
    return msgs


def get_message_for_student(message_id: str, student_id: str) -> dict | None:
    if not ObjectId.is_valid(message_id):
        return None
    doc = get_db().assistant_messages.find_one({
        "_id": ObjectId(message_id),
        "student_id": student_id,
    })
    if doc:
        doc["_id_str"] = str(doc["_id"])
    return doc


# ---------------------------------------------------------------------------
# Response Cache (keyed by record versions + template + language + normalized question)
# ---------------------------------------------------------------------------
def build_cache_key(
    record_key: str,
    source_versions: dict,
    template_key: str,
    language: str,
    question: str,
    owner_key: str = "",
) -> str:
    payload = {
        "record_key": record_key,
        "source_versions": source_versions,
        "template_key": template_key,
        "language": language,
        "q": normalize_question(question),
    }
    if owner_key:  # personal answer: never share it with another student
        payload["owner"] = owner_key
    raw = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_cached_answer(cache_key: str) -> dict | None:
    return get_db().assistant_cache.find_one({"cache_key": cache_key})


def save_cached_answer(cache_key: str, answer_text: str, is_insufficient: bool):
    get_db().assistant_cache.update_one(
        {"cache_key": cache_key},
        {
            "$set": {
                "cache_key": cache_key,
                "answer_text": answer_text,
                "is_insufficient": is_insufficient,
                "cached_at": utcnow(),
            }
        },
        upsert=True,
    )


# ---------------------------------------------------------------------------
# Per-User Daily Request Quota
# ---------------------------------------------------------------------------
def get_daily_usage(student_id: str) -> dict:
    day = _today_key()
    doc = get_db().assistant_usage.find_one({"student_id": student_id, "day": day})
    used = int(doc.get("count", 0)) if doc else 0
    return {
        "used": used,
        "limit": DAILY_REQUEST_LIMIT,
        "remaining": max(0, DAILY_REQUEST_LIMIT - used),
        "limit_reached": used >= DAILY_REQUEST_LIMIT,
    }


def increment_daily_usage(student_id: str) -> int:
    day = _today_key()
    doc = get_db().assistant_usage.find_one_and_update(
        {"student_id": student_id, "day": day},
        {"$inc": {"count": 1}, "$set": {"updated_at": utcnow()}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(doc.get("count", 1))