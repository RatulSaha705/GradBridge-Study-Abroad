"""Community comparison data for scholarships.

Two collections, deliberately separate from the official catalog:
  comparison_votes     { user_id, scholarship_id, category, score, updated_at }
  comparison_comments  { user_id, scholarship_id, category, body, created_at }

One vote per user per scholarship per category, enforced by a unique index.
Votes and comments are aggregated on read. The catalog's own fields are never
modified by this module, so official information and community opinion stay distinct.
"""

from bson import ObjectId

from ...auth_utils import utcnow
from ...db import get_db
from .comparison_constants import (
    CATEGORY_KEYS,
    SCORE_MIN,
    SCORE_MAX,
    MAX_COMMENT_CHARS,
)


def get_votes():
    return get_db().comparison_votes


def get_comments():
    return get_db().comparison_comments


def _oid(value):
    return ObjectId(value) if ObjectId.is_valid(str(value)) else None


def _valid_category(category: str) -> bool:
    return category in CATEGORY_KEYS


def _valid_score(value) -> bool:
    try:
        score = int(value)
    except (TypeError, ValueError):
        return False
    return SCORE_MIN <= score <= SCORE_MAX


def _normalize_comment(body: str):
    text = (body or "").strip()
    if not text:
        return None
    return text[:MAX_COMMENT_CHARS]


def ensure_indexes():
    """Create the one-vote-per-user constraint. Safe to call repeatedly."""
    get_votes().create_index(
        [("user_id", 1), ("scholarship_id", 1), ("category", 1)], unique=True
    )
    get_comments().create_index(
        [("scholarship_id", 1), ("category", 1), ("created_at", -1)]
    )


# ---------------------------------------------------------------- votes

def cast_vote(user_id: str, scholarship_id: str, category: str, score) -> bool:
    """Upsert one vote. Returns True if the score changed, False if unchanged/new."""
    oid = _oid(scholarship_id)
    if not oid or not _valid_category(category) or not _valid_score(score):
        return False
    existing = get_votes().find_one({
        "user_id": user_id, "scholarship_id": oid, "category": category,
    })
    new_score = int(score)
    if existing and existing.get("score") == new_score:
        return False
    get_votes().replace_one(
        {"user_id": user_id, "scholarship_id": oid, "category": category},
        {
            "user_id": user_id,
            "scholarship_id": oid,
            "category": category,
            "score": new_score,
            "updated_at": utcnow(),
        },
        upsert=True,
    )
    return True


def has_voted(user_id: str, scholarship_id: str, category: str) -> bool:
    oid = _oid(scholarship_id)
    if not oid or not _valid_category(category):
        return False
    return bool(get_votes().find_one({
        "user_id": user_id, "scholarship_id": oid, "category": category,
    }))


def my_votes(user_id: str, scholarship_ids: list[str]) -> dict[str, dict[str, int]]:
    """{scholarship_id: {category: score}} for the given ids and user."""
    objects = [_oid(sid) for sid in scholarship_ids if _oid(sid)]
    if not objects:
        return {}
    rows = get_votes().find({"user_id": user_id, "scholarship_id": {"$in": objects}})
    out = {}
    for row in rows:
        out.setdefault(str(row["scholarship_id"]), {})[row["category"]] = row["score"]
    return out


# ---------------------------------------------------------------- comments

def add_comment(user_id: str, scholarship_id: str, category: str, body: str) -> bool:
    oid = _oid(scholarship_id)
    text = _normalize_comment(body)
    if not oid or not _valid_category(category) or text is None:
        return False
    get_comments().insert_one({
        "user_id": user_id,
        "scholarship_id": oid,
        "category": category,
        "body": text,
        "created_at": utcnow(),
    })
    return True


def comments_for(scholarship_id: str, category: str, limit: int = 20) -> list[dict]:
    oid = _oid(scholarship_id)
    if not oid or not _valid_category(category):
        return []
    return list(get_comments().find(
        {"scholarship_id": oid, "category": category}
    ).sort("created_at", -1).limit(limit))


# ---------------------------------------------------------------- aggregation

def _summarise_scores(scores: list[int]) -> dict:
    return {
        "mean": round(sum(scores) / len(scores), 2) if scores else None,
        "count": len(scores),
        "min": min(scores) if scores else None,
        "max": max(scores) if scores else None,
        "distribution": {str(s): scores.count(s) for s in range(SCORE_MIN, SCORE_MAX + 1)},
    }


def _attach_authors(comments: list[dict]) -> list[dict]:
    """Add display name to each comment without leaking account details."""
    ids = {c["user_id"] for c in comments if c["user_id"]}
    if not ids:
        return comments
    keys = [_oid(i) for i in ids] + list(ids)
    users = {
        str(u["_id"]): u
        for u in get_db().users.find({"_id": {"$in": keys}}, {"name": 1})
    }
    for c in comments:
        author = users.get(str(c["user_id"]))
        c["user_name"] = author["name"] if author else "Former member"
    return comments


def get_comparison_data(scholarship_ids: list[str]) -> dict[str, dict]:
    """Aggregate votes and comments per scholarship and category.

    Returns {scholarship_id: {category: {mean, count, min, max, distribution,
    comment_count, comments}}}. Categories with no votes have count 0 and mean None.
    """
    objects = [_oid(sid) for sid in dict.fromkeys(scholarship_ids) if _oid(sid)]
    if not objects:
        return {}

    vote_rows = list(get_votes().find({"scholarship_id": {"$in": objects}}))
    grouped_votes = {}
    for row in vote_rows:
        grouped_votes.setdefault(str(row["scholarship_id"]), {}).setdefault(
            row["category"], []
        ).append(row["score"])

    comment_rows = list(get_comments().find({"scholarship_id": {"$in": objects}}))
    grouped_comments = {}
    for row in comment_rows:
        grouped_comments.setdefault(str(row["scholarship_id"]), {}).setdefault(
            row["category"], []
        ).append(row)

    out = {}
    for sid in {str(o) for o in objects}:
        cats = grouped_votes.get(sid, {})
        cmts = grouped_comments.get(sid, {})
        out[sid] = {}
        for category in CATEGORY_KEYS:
            scores = cats.get(category, [])
            comments = _attach_authors(
                sorted(cmts.get(category, []), key=lambda c: c.get("created_at"), reverse=True)
            )
            summary = _summarise_scores(scores)
            summary["comment_count"] = len(comments)
            summary["comments"] = comments
            out[sid][category] = summary
    return out


def summarise(scholarship_ids: list[str]) -> dict[str, dict]:
    """Per-scholarship summary used by list views and comparisons.

    Community-only fields are separate from catalog fields so callers cannot mistake
    them for official scholarship data.
    """
    data = get_comparison_data(scholarship_ids)
    out = {}
    for sid in scholarship_ids:
        oid = _oid(sid)
        if not oid:
            continue
        categories = data.get(str(oid), {})
        scored = [c["mean"] for c in categories.values() if c["mean"] is not None]
        out[str(oid)] = {
            "community_rating": round(sum(scored) / len(scored), 2) if scored else None,
            "voted_categories": len(scored),
            "total_votes": sum(c["count"] for c in categories.values()),
            "total_comments": sum(c["comment_count"] for c in categories.values()),
            "categories": categories,
        }
    return out