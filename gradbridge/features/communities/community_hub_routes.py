"""Hub list, community page, join, leave, saved discussions."""
from flask import render_template, request, redirect, url_for, flash, abort
from ...auth_utils import login_required, role_required, get_current_user, log_activity
from . import communities_bp
from .community_constants import COUNTRY_HUBS, POST_TOPICS, POST_TYPES
from .community_db import (
    get_community, list_communities, joined_ids, is_member,
    join_community, leave_community, member_count,
)
from .community_post_db import list_posts, list_saved_posts
from .community_security import can_post


@communities_bp.route("/")
@login_required
def index():
    user = get_current_user()
    communities = list_communities()
    grouped = {country: {"hub": None, "universities": []} for country in COUNTRY_HUBS}
    for c in communities:
        c["id"] = str(c["_id"])
        c["members"] = member_count(c["id"])
        if c["kind"] == "country":
            grouped[c["country"]]["hub"] = c
        else:
            grouped[c["country"]]["universities"].append(c)
    return render_template(
        "community_index.html", grouped=grouped, joined=joined_ids(str(user["_id"]))
    )


@communities_bp.route("/c/<slug>")
@login_required
def view_community(slug):
    community = get_community(slug)
    if not community:
        abort(404)
    user = get_current_user()
    community_id = str(community["_id"])
    joined = is_member(community_id, str(user["_id"]))

    filters = {
        "post_type": request.args.get("post_type", ""),
        "topic": request.args.get("topic", ""),
        "q": request.args.get("q", "").strip(),
    }
    page = max(request.args.get("page", 1, type=int), 1)
    posts, has_next = list_posts(community_id, page=page, **filters)

    return render_template(
        "community_view.html",
        community=community, posts=posts, joined=joined, filters=filters,
        page=page, has_next=has_next, members=member_count(community_id),
        may_post=can_post(user, joined), topics=POST_TOPICS, post_types=POST_TYPES,
    )


@communities_bp.route("/c/<slug>/join", methods=["POST"])
@role_required("student")
def join(slug):
    community = get_community(slug)
    if not community:
        abort(404)
    user = get_current_user()
    join_community(str(community["_id"]), str(user["_id"]))
    log_activity("community_joined", user["email"], community["name"])
    flash(f"You joined {community['name']}.", "success")
    return redirect(url_for("communities.view_community", slug=slug))


@communities_bp.route("/c/<slug>/leave", methods=["POST"])
@role_required("student")
def leave(slug):
    community = get_community(slug)
    if not community:
        abort(404)
    user = get_current_user()
    leave_community(str(community["_id"]), str(user["_id"]))
    log_activity("community_left", user["email"], community["name"])
    flash(f"You left {community['name']}.", "warning")
    return redirect(url_for("communities.view_community", slug=slug))


@communities_bp.route("/saved")
@login_required
def saved():
    posts = list_saved_posts(str(get_current_user()["_id"]))
    return render_template("community_saved.html", posts=posts, post_types=POST_TYPES)
