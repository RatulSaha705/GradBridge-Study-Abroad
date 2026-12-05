"""Posts, comments and saved discussions. Deletes are soft so moderators keep a record."""
import re
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .community_constants import PAGE_SIZE
from .community_db import find_by_id
from .community_security import role_badge


def attach_authors(docs: list) -> list:
    """Add id, author name and role badge to posts or comments."""
    ids = [ObjectId(d["author_id"]) for d in docs]
    users = {str(u["_id"]): u for u in get_db().users.find({"_id": {"$in": ids}})}
    for d in docs:
        author = users.get(d["author_id"])
        d["id"] = str(d["_id"])
        d["author_name"] = author["name"] if author else "Former member"
        d["badge"] = role_badge(author)
    return docs


def create_post(community_id: str, user_id: str, data: dict) -> str:
    now = utcnow()
    result = get_db().community_posts.insert_one({
        "community_id": community_id,
        "author_id": user_id,
        "title": data["title"],
        "body": data["body"],
        "post_type": data["post_type"],
        "topic": data["topic"],
        "status": "visible",
        "edited": False,
        "created_at": now,
        "updated_at": now,
    })
    return str(result.inserted_id)


def get_post(post_id: str):
    """Visible posts only."""
    doc = find_by_id("community_posts", post_id)
    return doc if doc and doc["status"] == "visible" else None


def list_posts(community_id: str, post_type: str = "", topic: str = "", q: str = "", page: int = 1):
    query = {"community_id": community_id, "status": "visible"}
    if post_type:
        query["post_type"] = post_type
    if topic:
        query["topic"] = topic
    if q:
        safe = {"$regex": re.escape(q), "$options": "i"}
        query["$or"] = [{"title": safe}, {"body": safe}]
    cursor = (get_db().community_posts.find(query).sort("created_at", -1)
              .skip((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1))
    docs = list(cursor)
    has_next = len(docs) > PAGE_SIZE
    return attach_authors(docs[:PAGE_SIZE]), has_next


def update_post(post_id, data: dict):
    get_db().community_posts.update_one(
        {"_id": post_id},
        {"$set": {**data, "edited": True, "updated_at": utcnow()}},
    )


def create_comment(post_id: str, user_id: str, body: str):
    now = utcnow()
    get_db().community_comments.insert_one({
        "post_id": post_id,
        "author_id": user_id,
        "body": body,
        "status": "visible",
        "edited": False,
        "created_at": now,
        "updated_at": now,
    })


def get_comment(comment_id: str):
    doc = find_by_id("community_comments", comment_id)
    return doc if doc and doc["status"] == "visible" else None


def list_comments(post_id: str):
    docs = list(get_db().community_comments.find(
        {"post_id": post_id, "status": "visible"}
    ).sort("created_at", 1))
    return attach_authors(docs)


def update_comment(comment_id, body: str):
    get_db().community_comments.update_one(
        {"_id": comment_id},
        {"$set": {"body": body, "edited": True, "updated_at": utcnow()}},
    )


def set_status(collection: str, doc_id, status: str):
    """status: 'deleted' (by author) or 'removed' (by moderator)."""
    get_db()[collection].update_one(
        {"_id": doc_id}, {"$set": {"status": status, "updated_at": utcnow()}}
    )


def toggle_saved(post_id: str, user_id: str) -> bool:
    col = get_db().community_saved
    key = {"post_id": post_id, "user_id": user_id}
    if col.delete_one(key).deleted_count:
        return False
    col.update_one(key, {"$setOnInsert": {"saved_at": utcnow()}}, upsert=True)
    return True


def is_saved(post_id: str, user_id: str) -> bool:
    return bool(get_db().community_saved.find_one({"post_id": post_id, "user_id": user_id}))


def list_saved_posts(user_id: str):
    rows = get_db().community_saved.find({"user_id": user_id}).sort("saved_at", -1)
    ids = [ObjectId(row["post_id"]) for row in rows]
    found = {d["_id"]: d for d in get_db().community_posts.find(
        {"_id": {"$in": ids}, "status": "visible"}
    )}
    return attach_authors([found[i] for i in ids if i in found])
