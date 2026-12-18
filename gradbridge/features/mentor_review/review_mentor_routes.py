"""Mentor side of Mentor SOP / CV Rubric Review: queue, fee setting, start and score."""

from functools import wraps

from flask import render_template, request, redirect, url_for, flash, abort

from ...auth_utils import login_required, role_required, get_current_user, log_activity
from . import review_db
from .review_constants import (DOC_KINDS, RUBRIC, SCORE_MIN, SCORE_MAX, MAX_TOTAL, FEE_MIN, FEE_MAX,
                               MAX_CRITERION_COMMENT_CHARS, MAX_FEEDBACK_CHARS)
from .review_student_routes import review_bp

QUEUE_TABS = {
    "waiting": ("Waiting", ["submitted"]),
    "in_review": ("In review", ["in_review"]),
    "done": ("Done", ["reviewed"]),
}


def verified_mentor_required(view):
    """Only admin-verified mentors may review (unverified mentors see a notice)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user.get("is_verified"):
            return render_template("review_queue.html", unverified=True, tabs=QUEUE_TABS, tab="waiting",
                                   reviews=[], counts={}, settings={}, doc_kinds=DOC_KINDS,
                                   fee_min=FEE_MIN, fee_max=FEE_MAX, max_total=MAX_TOTAL)
        return view(*args, **kwargs)
    return wrapped


def _assigned_or_404(request_id, user):
    doc = review_db.get_request(request_id)
    if not doc or doc["mentor_id"] != user["_id"]:
        abort(404)
    return doc


@review_bp.route("/mentor")
@login_required
@role_required("mentor")
@verified_mentor_required
def mentor_queue():
    user = get_current_user()
    tab = request.args.get("tab", "waiting")
    if tab not in QUEUE_TABS:
        tab = "waiting"
    counts = {k: len(review_db.list_for_mentor(user["_id"], v[1])) for k, v in QUEUE_TABS.items()}
    return render_template("review_queue.html", unverified=False, tabs=QUEUE_TABS, tab=tab, counts=counts,
                           reviews=review_db.list_for_mentor(user["_id"], QUEUE_TABS[tab][1]),
                           settings=review_db.get_mentor_settings(user["_id"]), doc_kinds=DOC_KINDS,
                           fee_min=FEE_MIN, fee_max=FEE_MAX, max_total=MAX_TOTAL)


@review_bp.route("/mentor/fee", methods=["POST"])
@login_required
@role_required("mentor")
@verified_mentor_required
def mentor_fee():
    user = get_current_user()
    try:
        fee = int(request.form.get("fee_bdt", "0"))
    except ValueError:
        fee = -1
    if not FEE_MIN <= fee <= FEE_MAX:
        flash(f"The fee must be a whole number from {FEE_MIN} to {FEE_MAX} BDT.", "error")
    else:
        review_db.set_mentor_settings(user["_id"], fee, request.form.get("accepting") == "on")
        flash("Saved. New requests use this fee; requests already submitted keep their fee.", "success")
    return redirect(url_for("reviews.mentor_queue"))


@review_bp.route("/<request_id>/start", methods=["POST"])
@login_required
@role_required("mentor")
@verified_mentor_required
def mentor_start(request_id):
    user = get_current_user()
    _assigned_or_404(request_id, user)
    if review_db.start_review(request_id, user["_id"]):
        flash("Review started. The student now sees 'In review'.", "success")
        return redirect(url_for("reviews.mentor_score", request_id=request_id))
    flash("This request cannot be started (it may be unpaid, already started or cancelled).", "error")
    return redirect(url_for("reviews.mentor_queue"))


@review_bp.route("/<request_id>/score", methods=["GET", "POST"])
@login_required
@role_required("mentor")
@verified_mentor_required
def mentor_score(request_id):
    user = get_current_user()
    doc = _assigned_or_404(request_id, user)
    if doc["status"] == "reviewed":
        return redirect(url_for("reviews.review_detail", request_id=request_id))
    if doc["status"] != "in_review":
        flash("Start the review from your queue first.", "error")
        return redirect(url_for("reviews.mentor_queue"))

    values = {"scores": {}, "comments": {}, "feedback": ""}
    if request.method == "POST":
        errors = []
        for key, label, _ in RUBRIC:
            raw = request.form.get(f"score_{key}", "")
            try:
                score = int(raw)
            except ValueError:
                score = None
            if score is None or not SCORE_MIN <= score <= SCORE_MAX:
                errors.append(f"Give '{label}' a score from {SCORE_MIN} to {SCORE_MAX}.")
            values["scores"][key] = score
            values["comments"][key] = (request.form.get(f"comment_{key}") or "").strip()[:MAX_CRITERION_COMMENT_CHARS]
        values["feedback"] = (request.form.get("overall_feedback") or "").strip()[:MAX_FEEDBACK_CHARS]
        if len(values["feedback"]) < 20:
            errors.append("Write some overall feedback (at least 20 characters) so the student knows what to improve.")
        if errors:
            for e in errors:
                flash(e, "error")
        elif review_db.save_review(request_id, user["_id"], values["scores"], values["comments"], values["feedback"]):
            log_activity("review_completed", user["email"], f"request={request_id}")
            flash("Review submitted. The student can now see your scores and feedback.", "success")
            return redirect(url_for("reviews.mentor_queue", tab="done"))
        else:
            flash("This review could not be saved (it may have been cancelled).", "error")

    return render_template("review_score.html", r=doc, rubric=RUBRIC, values=values, doc_kinds=DOC_KINDS,
                           score_min=SCORE_MIN, score_max=SCORE_MAX, max_total=MAX_TOTAL,
                           max_comment=MAX_CRITERION_COMMENT_CHARS, max_feedback=MAX_FEEDBACK_CHARS)
