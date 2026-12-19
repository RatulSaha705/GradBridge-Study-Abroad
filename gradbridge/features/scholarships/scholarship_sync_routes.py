from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity
from . import scholarships_bp
from .scholarship_constants import APPROVED_DESTINATIONS
from .scholarship_sync_service import (
    list_sources, add_source, delete_source, import_source,
    recheck_scholarship, scholarships_for_recheck,
)


@scholarships_bp.route("/admin/sync")
@role_required("admin")
def admin_sync():
    return render_template(
        "scholarship_admin_sync.html",
        sources=list_sources(),
        scholarships=scholarships_for_recheck(),
        destinations=APPROVED_DESTINATIONS,
    )


@scholarships_bp.route("/admin/sync/sources", methods=["POST"])
@role_required("admin")
def admin_sync_add_source():
    admin = get_current_user()
    error = add_source(request.form.get("url", ""), request.form.get("country", ""), admin["email"])
    flash(error or "Link added to the source list.", "error" if error else "success")
    return redirect(url_for("scholarships.admin_sync"))


@scholarships_bp.route("/admin/sync/sources/<source_id>/delete", methods=["POST"])
@role_required("admin")
def admin_sync_delete_source(source_id):
    delete_source(source_id)
    flash("Link removed.", "success")
    return redirect(url_for("scholarships.admin_sync"))


@scholarships_bp.route("/admin/sync/sources/<source_id>/import", methods=["POST"])
@role_required("admin")
def admin_sync_import(source_id):
    category, message = import_source(source_id)
    log_activity("scholarship_source_import", get_current_user()["email"], message[:120])
    flash(message, category)
    return redirect(url_for("scholarships.admin_sync"))


@scholarships_bp.route("/admin/sync/recheck/<scholarship_id>", methods=["POST"])
@role_required("admin")
def admin_sync_recheck(scholarship_id):
    category, message = recheck_scholarship(scholarship_id)
    log_activity("scholarship_recheck", get_current_user()["email"], message[:120])
    flash(message, category)
    return redirect(url_for("scholarships.admin_sync"))