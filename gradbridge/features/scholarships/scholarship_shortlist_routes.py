from flask import render_template, redirect, url_for, flash, request
from ...auth_utils import role_required, get_current_user, log_activity
from . import scholarships_bp
from .scholarship_catalog_db import get_scholarship_by_id
from .scholarship_shortlist_db import toggle_shortlist, get_shortlisted_scholarships


@scholarships_bp.route("/shortlist")
@role_required("student")
def view_shortlist():
    user = get_current_user()
    items = get_shortlisted_scholarships(str(user["_id"]))
    return render_template("scholarship_shortlist.html", scholarships=items)


@scholarships_bp.route("/<scholarship_id>/shortlist", methods=["POST"])
@role_required("student")
def toggle_shortlist_route(scholarship_id):
    user = get_current_user()
    item = get_scholarship_by_id(scholarship_id)
    if not item:
        flash("Scholarship not found.", "error")
        return redirect(url_for("scholarships.catalog_search"))

    added = toggle_shortlist(str(user["_id"]), scholarship_id)
    if added:
        log_activity("shortlist_added", user["email"], item["title"])
        flash(f"Added '{item['title']}' to your shortlist.", "success")
    else:
        log_activity("shortlist_removed", user["email"], item["title"])
        flash(f"Removed '{item['title']}' from your shortlist.", "warning")

    return redirect(request.referrer or url_for("scholarships.catalog_search"))