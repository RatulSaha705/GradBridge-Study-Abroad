"""Threads, comments, saving and reporting."""
from bson import ObjectId
from flask import render_template, request, redirect, url_for, flash, abort
from ...auth_utils import login_required, get_current_user, log_activity
from . import communities_bp
from .community_constants import (
    POST_TOPICS, POST_TYPES, REPORT_REASONS, TITLE_MAX, BODY_MAX, COMMENT_MAX,
)
from .community_db import find_by_id, get_community, is_member
from .community_post_db import (
    attach_authors, create_post, get_post, update_post, create_comment, get_comment,
    list_comments, update_comment, set_status, toggle_saved, is_saved,
)
from .community_report_db import create_report
from .community_security import can_post, can_comment, owns


def _load_post(post_id):
    """Return (post, community), or 404 if either is gone."""
    post = get_post(post_id)
    community = find_by_id("communities", post["community_id"]) if post else None
    if not community or not community["is_active"]:
        abort(404)
    return post, community


def _load_comment(comment_id):
    comment = get_comment(comment_id)
    if not comment:
        abort(404)
    post, community = _load_post(comment["post_id"])
    return comment, post, community


def _post_url(post):
    return url_for("communities.view_post", post_id=str(post["_id"]))


def _read_post_form():
    data = {k: request.form.get(k, "").strip() for k in ("title", "body", "post_type", "topic")}
    errors = []
    if not 5 <= len(data["title"]) <= TITLE_MAX:
        errors.append(f"Title must be 5 to {TITLE_MAX} characters.")
    if not 10 <= len(data["body"]) <= BODY_MAX:
        errors.append(f"Details must be 10 to {BODY_MAX} characters.")
    if data["post_type"] not in POST_TYPES:
        errors.append("Choose Question or Experience.")
    if data["topic"] not in POST_TOPICS:
        errors.append("Choose a supported postgraduate topic.")
    return data, errors


def _render_post_form(post, community, mode):
    return render_template(
        "community_post_form.html", post=post, community=community, mode=mode,
        topics=POST_TOPICS, post_types=POST_TYPES, title_max=TITLE_MAX, body_max=BODY_MAX,
    )


@communities_bp.route("/c/<slug>/new", methods=["GET", "POST"])
@login_required
def new_post(slug):
    community = get_community(slug)
    if not community:
        abort(404)
    user = get_current_user()
    if not can_post(user, is_member(str(community["_id"]), str(user["_id"]))):
        flash("Only students who joined this community can post.", "error")
        return redirect(url_for("communities.view_community", slug=slug))

    data = {}
    if request.method == "POST":
        data, errors = _read_post_form()
        if not errors:
            post_id = create_post(str(community["_id"]), str(user["_id"]), data)
            log_activity("community_post_created", user["email"], data["title"])
            flash("Your post is published.", "success")
            return redirect(url_for("communities.view_post", post_id=post_id))
        for error in errors:
            flash(error, "error")
    return _render_post_form(data, community, "create")


@communities_bp.route("/post/<post_id>")
@login_required
def view_post(post_id):
    post, community = _load_post(post_id)
    user = get_current_user()
    joined = is_member(str(community["_id"]), str(user["_id"]))
    attach_authors([post])
    return render_template(
        "community_post_detail.html",
        post=post, community=community, comments=list_comments(post_id),
        may_comment=can_comment(user, joined), saved=is_saved(post_id, str(user["_id"])),
        my_id=str(user["_id"]), reasons=REPORT_REASONS, post_types=POST_TYPES,
        comment_max=COMMENT_MAX,
    )


@communities_bp.route("/post/<post_id>/edit", methods=["GET", "POST"])
@login_required
def edit_post(post_id):
    post, community = _load_post(post_id)
    if not owns(get_current_user(), post):
        abort(403)

    if request.method == "POST":
        data, errors = _read_post_form()
        if not errors:
            update_post(post["_id"], data)
            flash("Post updated.", "success")
            return redirect(_post_url(post))
        for error in errors:
            flash(error, "error")
        post = {**post, **data}
    return _render_post_form(post, community, "edit")


@communities_bp.route("/post/<post_id>/delete", methods=["POST"])
@login_required
def delete_post(post_id):
    post, community = _load_post(post_id)
    user = get_current_user()
    if not owns(user, post):
        abort(403)
    set_status("community_posts", post["_id"], "deleted")
    log_activity("community_post_deleted", user["email"], post["title"])
    flash("Post deleted.", "warning")
    return redirect(url_for("communities.view_community", slug=community["slug"]))


@communities_bp.route("/post/<post_id>/comment", methods=["POST"])
@login_required
def add_comment(post_id):
    post, community = _load_post(post_id)
    user = get_current_user()
    if not can_comment(user, is_member(str(community["_id"]), str(user["_id"]))):
        abort(403)
    body = request.form.get("body", "").strip()
    if not 1 <= len(body) <= COMMENT_MAX:
        flash(f"Comment must be 1 to {COMMENT_MAX} characters.", "error")
    else:
        create_comment(post_id, str(user["_id"]), body)
    return redirect(_post_url(post))


@communities_bp.route("/comment/<comment_id>/edit", methods=["GET", "POST"])
@login_required
def edit_comment(comment_id):
    comment, post, _ = _load_comment(comment_id)
    if not owns(get_current_user(), comment):
        abort(403)
    if request.method == "POST":
        body = request.form.get("body", "").strip()
        if 1 <= len(body) <= COMMENT_MAX:
            update_comment(comment["_id"], body)
            flash("Comment updated.", "success")
            return redirect(_post_url(post))
        flash(f"Comment must be 1 to {COMMENT_MAX} characters.", "error")
    return render_template(
        "community_comment_form.html", comment=comment, post=post, comment_max=COMMENT_MAX
    )


@communities_bp.route("/comment/<comment_id>/delete", methods=["POST"])
@login_required
def delete_comment(comment_id):
    comment, post, _ = _load_comment(comment_id)
    if not owns(get_current_user(), comment):
        abort(403)
    set_status("community_comments", comment["_id"], "deleted")
    flash("Comment deleted.", "warning")
    return redirect(_post_url(post))


@communities_bp.route("/post/<post_id>/save", methods=["POST"])
@login_required
def save_post(post_id):
    post, _ = _load_post(post_id)
    added = toggle_saved(post_id, str(get_current_user()["_id"]))
    flash("Discussion saved." if added else "Removed from saved discussions.", "success")
    return redirect(_post_url(post))


@communities_bp.route("/report/<target_type>/<target_id>", methods=["POST"])
@login_required
def report(target_type, target_id):
    if target_type == "post":
        target, _ = _load_post(target_id)
        post = target
    elif target_type == "comment":
        target, post, _ = _load_comment(target_id)
    else:
        abort(404)

    user = get_current_user()
    reason = request.form.get("reason", "")
    if owns(user, target):
        flash("You cannot report your own content.", "error")
    elif reason not in REPORT_REASONS:
        flash("Choose a reason for the report.", "error")
    elif create_report(target_type, str(ObjectId(target_id)), str(post["_id"]),
                       str(user["_id"]), reason):
        log_activity("community_reported", user["email"], f"{target_type}:{target_id}")
        flash("Report sent to the moderators.", "success")
    else:
        flash("You have already reported this.", "warning")
    return redirect(_post_url(post))
