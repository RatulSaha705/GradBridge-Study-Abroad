"""Community comparison of scholarships: pick 2-5, vote on categories, read results.

Routes are scoped to the community layer only. Official catalog data is loaded for
context but never edited; community opinion is aggregated and labelled separately.
"""

from flask import render_template, request, redirect, url_for, flash, jsonify
from bson import ObjectId

from ...auth_utils import login_required, role_required, get_current_user, log_activity
from . import scholarships_bp
from .comparison_constants import (
    CATEGORIES,
    CATEGORY_KEYS,
    SCORE_MIN,
    SCORE_MAX,
    MIN_VOTES_TO_SHOW_RANK,
    MAX_COMMENT_CHARS,
)
from .comparison_db import (
    ensure_indexes,
    cast_vote,
    my_votes,
    add_comment,
    summarise,
)
from .scholarship_catalog_db import get_scholarship_by_id

MAX_SELECTION = 5
MIN_SELECTION = 2


def _selection_ids() -> list[str]:
    raw = request.values.get("ids", "")
    ids = [part.strip() for part in raw.split(",") if part.strip()]
    seen, valid = set(), []
    for sid in ids:
        if sid in seen:
            continue
        seen.add(sid)
        valid.append(sid)
    return valid[:MAX_SELECTION]


def _valid_public_id(sid: str) -> bool:
    return bool(ObjectId.is_valid(str(sid))) and get_scholarship_by_id(sid) is not None


def _load_selected() -> list[dict]:
    chosen = []
    for sid in _selection_ids():
        item = get_scholarship_by_id(sid)
        if item and item.get("status") == "published":
            chosen.append(item)
    return sorted(chosen, key=lambda s: (s.get("deadline") or "zzzz", s.get("title", "")))


def _community_payload(scholarships: list[dict]) -> dict:
    """Community aggregates keyed by scholarship id, with the voter's own scores."""
    user = get_current_user()
    ids = [s["id"] for s in scholarships]
    data = summarise(ids)
    votes = my_votes(str(user["_id"]), ids) if user else {}
    for sid in ids:
        entry = data.get(sid)
        if entry is None:
            entry = data[sid] = {
                "community_rating": None, "voted_categories": 0, "total_votes": 0,
                "total_comments": 0, "categories": {},
            }
        entry["my_votes"] = votes.get(sid, {})
    return data


def _category_view(category_key: str, stats: dict, my_score) -> dict:
    """Flatten one category's aggregate for the template."""
    dist = stats.get("distribution") or {}
    distribution = {str(k): dist.get(str(k), 0) for k in range(SCORE_MIN, SCORE_MAX + 1)}
    top = max(distribution, key=lambda k: distribution[k]) if any(distribution.values()) else None
    count = stats.get("count", 0)
    return {
        "key": category_key,
        "label": CATEGORIES[category_key]["label"],
        "icon": CATEGORIES[category_key]["icon"],
        "help": CATEGORIES[category_key]["help"],
        "mean": stats.get("mean"),
        "count": count,
        "min": stats.get("min"),
        "max": stats.get("max"),
        "distribution": distribution,
        "distribution_total": sum(distribution.values()),
        "top_score": int(top) if top is not None else None,
        "comment_count": stats.get("comment_count", 0),
        "comments": stats.get("comments", []),
        "my_score": my_score,
        "rankable": count >= MIN_VOTES_TO_SHOW_RANK,
    }


def _build_view(scholarships: list[dict]) -> dict:
    data = _community_payload(scholarships)
    view = []
    for s in scholarships:
        entry = data.get(s["id"], {})
        cats = {
            key: _category_view(key, entry.get("categories", {}).get(key, {}),
                                entry.get("my_votes", {}).get(key))
            for key in CATEGORY_KEYS
        }
        rated = [c["mean"] for c in cats.values() if c["mean"] is not None]
        view.append({
            "id": s["id"],
            "title": s["title"],
            "institution": s.get("institution"),
            "destination": s.get("destination"),
            "intake": s.get("intake"),
            "deadline": s.get("deadline"),
            "funding_coverage": s.get("funding_coverage"),
            "is_expired": s.get("is_expired", False),
            "categories": cats,
            "community_rating": round(sum(rated) / len(rated), 2) if rated else None,
            "total_votes": entry.get("total_votes", 0),
            "total_comments": entry.get("total_comments", 0),
        })
    return {"scholarships": view}


# ---------------------------------------------------------------- pages

@scholarships_bp.route("/compare", methods=["GET", "POST"])
@login_required
@role_required("student")
def scholarship_compare():
    ensure_indexes()

    if request.method == "POST":
        action = request.values.get("action")
        sid = request.values.get("scholarship_id", "")
        category = request.values.get("category", "")
        back = url_for("scholarships.scholarship_compare", ids=request.values.get("ids", ""))

        if action == "vote":
            if not _valid_public_id(sid) or category not in CATEGORY_KEYS:
                flash("That comparison could not be updated.", "error")
                return redirect(back)
            if cast_vote(str(get_current_user()["_id"]), sid, category, request.values.get("score", "")):
                flash("Your vote was recorded. Results update with every vote.", "success")
            else:
                flash("That vote was already recorded.", "info")
            return redirect(back)

        if action == "comment":
            if not _valid_public_id(sid) or category not in CATEGORY_KEYS:
                flash("That comment could not be posted.", "error")
                return redirect(back)
            if add_comment(str(get_current_user()["_id"]), sid, category,
                           request.values.get("body", "")):
                log_activity("comparison_comment", get_current_user()["email"], f"{sid}:{category}")
                flash("Comment posted.", "success")
            else:
                flash(f"Comments are limited to {MAX_COMMENT_CHARS} characters.", "error")
            return redirect(back)

    selected = _load_selected()
    if len(selected) < MIN_SELECTION:
        return render_template(
            "scholarship_compare.html", selected=[], max_selections=MAX_SELECTION,
        )

    view = _build_view(selected)
    return render_template(
        "scholarship_compare.html",
        selected=selected,
        view=view["scholarships"],
        max_selections=MAX_SELECTION,
        categories=CATEGORIES,
        category_keys=CATEGORY_KEYS,
        score_min=SCORE_MIN,
        score_max=SCORE_MAX,
        min_votes=MIN_VOTES_TO_SHOW_RANK,
    )


@scholarships_bp.route("/compare/api/results")
@login_required
def comparison_results_api():
    """JSON of community aggregates for the current selection."""
    ensure_indexes()
    selected = _load_selected()
    if len(selected) < MIN_SELECTION:
        return jsonify({"error": "select_at_least_two_scholarships"}), 400
    return jsonify(_build_view(selected))


# ---------------------------------------------------------------- picker

@scholarships_bp.route("/compare/picker")
@login_required
def comparison_picker():
    """Searchable catalog list to build a comparison from."""
    from .scholarship_catalog_db import search_scholarships
    q = request.args.get("q", "").strip()
    results = search_scholarships(q=q, include_expired=True)[:50]
    return render_template(
        "scholarship_compare_picker.html",
        results=results,
        q=q,
        max_selections=MAX_SELECTION,
    )