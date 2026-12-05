"""Admin: approve university subcommunities and moderate reports."""
from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity
from . import communities_bp
from .community_constants import COUNTRY_HUBS
from .community_db import create_community, list_communities, set_community_active
from .community_report_db import list_open_reports, resolve_report


@communities_bp.route("/admin")
@role_required("admin")
def moderation():
    communities = list_communities(include_inactive=True)
    for c in communities:
        c["id"] = str(c["_id"])
    return render_template(
        "community_moderation.html", reports=list_open_reports(),
        universities=[c for c in communities if c["kind"] == "university"],
        countries=COUNTRY_HUBS,
    )


@communities_bp.route("/admin/universities", methods=["POST"])
@role_required("admin")
def add_university():
    admin = get_current_user()
    name = request.form.get("name", "").strip()[:100]
    country = request.form.get("country", "")
    if create_community(name, country, "university", admin["email"]):
        log_activity("community_university_added", admin["email"], f"{name} ({country})")
        flash(f"Added {name}.", "success")
    else:
        flash("Enter a new university name and one of the four countries.", "error")
    return redirect(url_for("communities.moderation"))


@communities_bp.route("/admin/universities/<community_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_university(community_id):
    admin = get_current_user()
    active = request.form.get("is_active") == "true"
    doc = set_community_active(community_id, active)
    if doc:
        log_activity("community_university_toggled", admin["email"], f"{doc['name']} active={active}")
        flash(f"Updated {doc['name']}.", "success")
    return redirect(url_for("communities.moderation"))


@communities_bp.route("/admin/reports/<report_id>/<action>", methods=["POST"])
@role_required("admin")
def review_report(report_id, action):
    admin = get_current_user()
    report = resolve_report(report_id, action, admin["email"])
    if report:
        log_activity(f"community_report_{action}", admin["email"],
                     f"{report['target_type']}:{report['target_id']}")
        flash("Report resolved.", "success")
    else:
        flash("Report not found or already processed.", "warning")
    return redirect(url_for("communities.moderation"))
