"""Communities and memberships."""
import re
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from ...db import get_db
from ...auth_utils import utcnow
from .community_constants import COUNTRY_HUBS

LEGACY_COMMUNITY_COUNTRIES = {
    "usa": "USA",
    "canada": "Canada",
    "australia": "Australia",
    "germany": "Germany",
    "mit": "USA",
    "stanford": "USA",
    "university-of-toronto": "Canada",
    "university-of-waterloo": "Canada",
    "university-of-melbourne": "Australia",
    "anu": "Australia",
    "tum": "Germany",
    "rwth-aachen": "Germany",
}
LEGACY_COUNTRY_SLUGS = {"usa", "canada", "australia", "germany"}


def find_by_id(collection: str, doc_id: str):
    """Return one document, or None for a missing or malformed id."""
    if not ObjectId.is_valid(doc_id):
        return None
    return get_db()[collection].find_one({"_id": ObjectId(doc_id)})


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def ensure_indexes():
    db = get_db()
    db.communities.create_index("slug", unique=True)
    db.community_members.create_index([("community_id", 1), ("user_id", 1)], unique=True)
    db.community_saved.create_index([("post_id", 1), ("user_id", 1)], unique=True)
    db.community_posts.create_index([("community_id", 1), ("status", 1), ("created_at", -1)])
    db.community_comments.create_index([("post_id", 1), ("created_at", 1)])
    db.community_reports.create_index([("status", 1), ("created_at", -1)])


def migrate_legacy_communities() -> int:
    """Add the country and kind fields expected by the current Communities feature."""
    db = get_db()
    migrated = 0
    for slug, country in LEGACY_COMMUNITY_COUNTRIES.items():
        name = f"{country} Hub" if slug in LEGACY_COUNTRY_SLUGS else None
        fields = {
            "country": country,
            "kind": "country" if slug in LEGACY_COUNTRY_SLUGS else "university",
        }
        if name:
            fields["name"] = name
        result = db.communities.update_one(
            {"slug": slug, "kind": {"$exists": False}},
            {"$set": fields},
        )
        migrated += result.modified_count
    return migrated


def create_community(name: str, country: str, kind: str, created_by: str) -> bool:
    """kind is 'country' or 'university'. Returns False if invalid or already there."""
    name = (name or "").strip()
    slug = slugify(name if kind == "country" else f"{country} {name}")
    if country not in COUNTRY_HUBS or kind not in ("country", "university") or not slug:
        return False
    duplicate_query = {"country": country, "kind": kind}
    if kind == "university":
        duplicate_query["name"] = name
    if (get_db().communities.find_one({"slug": slug})
            or get_db().communities.find_one(duplicate_query)):
        return False
    try:
        get_db().communities.insert_one({
            "name": name,
            "slug": slug,
            "country": country,
            "kind": kind,
            "is_active": True,
            "created_by": created_by,
            "created_at": utcnow(),
        })
    except DuplicateKeyError:
        return False
    return True


def get_community(slug: str):
    return get_db().communities.find_one({"slug": slug, "is_active": True})


def list_communities(include_inactive: bool = False):
    query = {} if include_inactive else {"is_active": True}
    return list(get_db().communities.find(query).sort([("country", 1), ("name", 1)]))


def set_community_active(community_id: str, is_active: bool):
    doc = find_by_id("communities", community_id)
    if not doc or doc["kind"] != "university":
        return None
    get_db().communities.update_one({"_id": doc["_id"]}, {"$set": {"is_active": is_active}})
    return doc


def joined_ids(user_id: str) -> set:
    rows = get_db().community_members.find({"user_id": user_id})
    return {row["community_id"] for row in rows}


def is_member(community_id: str, user_id: str) -> bool:
    return bool(get_db().community_members.find_one(
        {"community_id": community_id, "user_id": user_id}
    ))


def join_community(community_id: str, user_id: str):
    get_db().community_members.update_one(
        {"community_id": community_id, "user_id": user_id},
        {"$setOnInsert": {"joined_at": utcnow()}},
        upsert=True,
    )


def leave_community(community_id: str, user_id: str):
    get_db().community_members.delete_one({"community_id": community_id, "user_id": user_id})


def member_count(community_id: str) -> int:
    return get_db().community_members.count_documents({"community_id": community_id})
