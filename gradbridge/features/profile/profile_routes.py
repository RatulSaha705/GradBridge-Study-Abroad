from flask import Blueprint, render_template, request, redirect, url_for, flash
from ...auth_utils import login_required, get_current_user, log_activity
from .profile_db import update_user_profile

profile_bp = Blueprint(
    "profile",
    __name__,
    url_prefix="/profile",
    template_folder="frontend",
)


def _split_csv(value: str):
    return [item.strip() for item in value.split(",") if item.strip()]


@profile_bp.route("/", methods=["GET", "POST"])
@login_required
def view_profile():
    user = get_current_user()
    role = user["role"]

    if role == "admin":
        flash("Admins manage accounts from the Admin Control Center.", "warning")
        return redirect(url_for("dashboard.admin_dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip() or user["name"]

        if role == "student":
            profile_data = {
                "cgpa": request.form.get("cgpa", "").strip(),
                "degree_level": request.form.get("degree_level", "").strip(),
                "completed_courses": _split_csv(request.form.get("completed_courses", "")),
                "research_interests": _split_csv(request.form.get("research_interests", "")),
                "skills": _split_csv(request.form.get("skills", "")),
                "ielts_score": request.form.get("ielts_score", "").strip(),
                "ielts_valid_until": request.form.get("ielts_valid_until", "").strip(),
                "ielts_test_date": request.form.get("ielts_test_date", "").strip(),
                "gre_score": request.form.get("gre_score", "").strip(),
                "gre_valid_until": request.form.get("gre_valid_until", "").strip(),
                "gre_test_date": request.form.get("gre_test_date", "").strip(),
            }
        elif role == "professor":
            profile_data = {
                "institution": request.form.get("institution", "").strip(),
                "research_areas": _split_csv(request.form.get("research_areas", "")),
                "publications": _split_csv(request.form.get("publications", "")),
                "funding_availability": request.form.get("funding_availability", "Unknown").strip(),
            }
        else:  # mentor
            profile_data = {
                "university": request.form.get("university", "").strip(),
                "graduation_year": request.form.get("graduation_year", "").strip(),
                "study_abroad_background": request.form.get("study_abroad_background", "").strip(),
                "expertise": _split_csv(request.form.get("expertise", "")),
            }

        update_user_profile(str(user["_id"]), name, profile_data)
        log_activity("profile_updated", user["email"], f"role={role}")
        flash("Profile saved successfully.", "success")
        return redirect(url_for("profile.view_profile"))

    template_map = {
        "student": "student_profile.html",
        "professor": "professor_profile.html",
        "mentor": "mentor_profile.html",
    }
    return render_template(template_map[role], user=user)