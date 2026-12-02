from flask import Blueprint, render_template, redirect, url_for
from ...auth_utils import login_required, role_required, get_current_user
from .dashboard_db import get_admin_dashboard_stats

dashboard_bp = Blueprint(
    "dashboard",
    __name__,
    url_prefix="/dashboard",
    template_folder="frontend",
)


@dashboard_bp.route("/")
@login_required
def home():
    role = get_current_user()["role"]
    return redirect(url_for(f"dashboard.{role}_dashboard"))


@dashboard_bp.route("/student")
@role_required("student")
def student_dashboard():
    return render_template("student_dashboard.html", user=get_current_user())


@dashboard_bp.route("/professor")
@role_required("professor")
def professor_dashboard():
    return render_template("professor_dashboard.html", user=get_current_user())


@dashboard_bp.route("/mentor")
@role_required("mentor")
def mentor_dashboard():
    return render_template("mentor_dashboard.html", user=get_current_user())


@dashboard_bp.route("/admin")
@role_required("admin")
def admin_dashboard():
    stats = get_admin_dashboard_stats()
    return render_template("admin_dashboard.html", user=get_current_user(), stats=stats)