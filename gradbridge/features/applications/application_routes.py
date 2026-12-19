"""Flask routes for Application, Document Readiness, and Offer Manager (students only)."""

from bson import ObjectId
from flask import render_template, request, redirect, url_for, flash, abort

from ...db import get_db
from ...auth_utils import login_required, role_required, get_current_user, log_activity
from . import applications_bp
from . import application_db
from .application_constants import (
    APPLICATION_STATUSES,
    REFEREE_STATUSES,
    OFFER_DECISIONS,
    OFFER_STATUS_CODES,
)


def _student_sop_docs(student_id: str) -> tuple[list[dict], dict]:
    """Load saved SOP, LOM, and CV drafts from Module 3 sop_documents."""
    docs = list(
        get_db()
        .sop_documents.find({"student_id": ObjectId(student_id)})
        .sort("updated_at", -1)
    )
    enriched = []
    docs_map = {}
    for d in docs:
        sid = str(d["_id"])
        d["id"] = sid
        d["versions_list"] = sorted(
            [v.get("no", 1) for v in (d.get("versions") or [])], reverse=True
        ) or [d.get("current_version", 1)]
        enriched.append(d)
        docs_map[sid] = d
    return enriched, docs_map


def _student_budget_scenarios(student_id: str) -> list[dict]:
    """Optionally load student's BDT budget scenarios from Module 2 for offer cost linking."""
    try:
        from ..budget_planner.budget_db import get_scenarios_by_student
        from ..budget_planner.budget_calc import calculate_budget_scenario

        scenarios = get_scenarios_by_student(ObjectId(student_id))
        result = []
        for s in scenarios:
            calc = calculate_budget_scenario(s)
            net_cost = calc.get("total_cost_bdt") or calc.get("grand_total_bdt") or calc.get("gap_bdt") or 0
            result.append({
                "id": str(s["_id"]),
                "name": s.get("name", "Budget scenario"),
                "destination": s.get("destination", ""),
                "total_bdt": float(net_cost),
            })
        return result
    except Exception:
        return []


def _published_catalog_options():
    """Fetch published programs and scholarships for the New Application picker."""
    db = get_db()
    programs = list(
        db.programs.find(
            {"status": "published"},
            {"program_name": 1, "institution_name": 1, "institution": 1, "country": 1, "degree_level": 1, "intake": 1},
        ).sort("program_name", 1).limit(200)
    )
    for p in programs:
        p["id"] = str(p["_id"])
        p["inst"] = p.get("institution_name") or p.get("institution") or ""

    scholarships = list(
        db.scholarships.find(
            {"status": "published"},
            {"title": 1, "destination": 1, "deadline": 1},
        ).sort("title", 1).limit(200)
    )
    for s in scholarships:
        s["id"] = str(s["_id"])

    return programs, scholarships


@applications_bp.route("/")
@login_required
@role_required("student")
def applications_list():
    """B5-P06: Centralized Applications Overview Dashboard."""
    user = get_current_user()
    student_id = str(user["_id"])

    _, sop_docs_map = _student_sop_docs(student_id)
    all_apps = application_db.get_applications_for_student(student_id, sop_docs_map)

    active_apps = [a for a in all_apps if not a.get("archived")]
    offer_apps = [a for a in active_apps if a.get("is_offer")]
    archived_apps = [a for a in all_apps if a.get("archived")]

    # KPI metrics
    due_30_count = sum(
        1 for a in active_apps
        if a.get("days_left") is not None
        and a["days_left"] <= 30
        and a.get("status") not in ("submitted", "offer_conditional", "offer_unconditional", "rejected", "withdrawn")
    )
    missing_docs_total = sum(
        a.get("missing_required_count", 0)
        for a in active_apps
        if a.get("status") not in ("submitted", "offer_conditional", "offer_unconditional", "rejected", "withdrawn")
    )

    tab = request.args.get("tab", "active")
    if tab not in ("active", "offers", "archived"):
        tab = "active"

    sort_by = request.args.get("sort", "readiness")
    if sort_by not in ("readiness", "deadline", "updated"):
        sort_by = "readiness"

    if tab == "offers":
        visible = list(offer_apps)
    elif tab == "archived":
        visible = list(archived_apps)
    else:
        visible = list(active_apps)

    if sort_by == "readiness":
        visible.sort(key=lambda a: (a["readiness_pct"], a["days_left"] if a["days_left"] is not None else 9999))
    elif sort_by == "deadline":
        visible.sort(key=lambda a: (a["days_left"] if a["days_left"] is not None else 9999, a["readiness_pct"]))
    else:
        visible.sort(key=lambda a: a.get("updated_at"), reverse=True)

    # Highlight the row needing the most attention (B5-P06)
    top_attention_id = None
    if tab == "active" and visible:
        best = max(visible, key=lambda a: a.get("attention_score", 0))
        if best.get("attention_score", 0) > 0:
            top_attention_id = best["id"]

    # Pre-fill form when redirected from Programs or Scholarships tabs
    prefill = {}
    db = get_db()
    req_program_id = (request.args.get("program_id") or "").strip()
    req_scholarship_id = (request.args.get("scholarship_id") or "").strip()

    if req_program_id and ObjectId.is_valid(req_program_id):
        prog = db.programs.find_one({"_id": ObjectId(req_program_id)})
        if prog:
            prefill = {
                "source_label": "Programs directory",
                "program_id": str(prog["_id"]),
                "program_name": prog.get("program_name", ""),
                "university": prog.get("institution_name") or prog.get("institution") or "",
                "country": prog.get("country", ""),
                "degree_level": prog.get("degree_level", ""),
                "intake": prog.get("intake", ""),
                "deadline": str(prog.get("deadline") or "")[:10],
                "portal_url": prog.get("source_url", ""),
                "scholarship_id": "",
                "scholarship_title": "",
            }

    if req_scholarship_id and ObjectId.is_valid(req_scholarship_id):
        sch = db.scholarships.find_one({"_id": ObjectId(req_scholarship_id)})
        if sch:
            deg = sch.get("degree_level", "")
            if isinstance(deg, list):
                deg = ", ".join(str(x) for x in deg if x)
            raw_deadline = str(sch.get("deadline") or "").strip()
            iso_deadline = raw_deadline[:10] if len(raw_deadline) >= 10 and raw_deadline[4] == "-" else ""

            prefill.update({
                "source_label": prefill.get("source_label") or "Scholarship catalog",
                "scholarship_id": str(sch["_id"]),
                "scholarship_title": sch.get("title", ""),
                "program_name": prefill.get("program_name") or sch.get("title", ""),
                "university": prefill.get("university") or sch.get("institution", ""),
                "country": prefill.get("country") or sch.get("destination", ""),
                "degree_level": prefill.get("degree_level") or deg,
                "intake": prefill.get("intake") or sch.get("intake", ""),
                "deadline": prefill.get("deadline") or iso_deadline,
                "portal_url": prefill.get("portal_url") or sch.get("official_url", ""),
            })

    return render_template(
        "applications_list.html",
        apps=visible,
        tab=tab,
        sort_by=sort_by,
        top_attention_id=top_attention_id,
        counts={
            "active": len(active_apps),
            "offers": len(offer_apps),
            "archived": len(archived_apps),
            "due_30": due_30_count,
            "missing_docs": missing_docs_total,
        },
        prefill=prefill,
        open_new_form=bool(prefill),
        statuses=APPLICATION_STATUSES,
    )


@applications_bp.route("/new", methods=["POST"])
@login_required
@role_required("student")
def create_application():
    """Create a new program-specific application."""
    user = get_current_user()
    student_id = str(user["_id"])

    program_id = (request.form.get("program_id") or "").strip()
    program_name = (request.form.get("program_name") or "").strip()
    university = (request.form.get("university") or "").strip()
    country = (request.form.get("country") or "").strip()
    degree_level = (request.form.get("degree_level") or "").strip()
    intake = (request.form.get("intake") or "").strip()
    deadline = (request.form.get("deadline") or "").strip()
    portal_url = (request.form.get("portal_url") or "").strip()
    scholarship_id = (request.form.get("scholarship_id") or "").strip()
    scholarship_title = (request.form.get("scholarship_title") or "").strip()
    notes = (request.form.get("notes") or "").strip()

    db = get_db()
    if program_id and ObjectId.is_valid(program_id):
        prog = db.programs.find_one({"_id": ObjectId(program_id)})
        if prog:
            program_name = program_name or prog.get("program_name", "")
            university = university or prog.get("institution_name") or prog.get("institution") or ""
            country = country or prog.get("country", "")
            degree_level = degree_level or prog.get("degree_level", "")
            intake = intake or prog.get("intake", "")

    if scholarship_id and ObjectId.is_valid(scholarship_id):
        sch = db.scholarships.find_one({"_id": ObjectId(scholarship_id)})
        if sch:
            scholarship_title = scholarship_title or sch.get("title", "")
            if not deadline and sch.get("deadline"):
                deadline = str(sch.get("deadline"))[:10]

    if not program_name or not university:
        flash("Please select a program or enter both the program name and university.", "error")
        return redirect(url_for("applications.applications_list"))

    app_id = application_db.create_application(
        student_id,
        {
            "program_id": program_id,
            "program_name": program_name,
            "university": university,
            "country": country,
            "degree_level": degree_level,
            "intake": intake,
            "deadline": deadline,
            "portal_url": portal_url,
            "scholarship_id": scholarship_id,
            "scholarship_title": scholarship_title,
            "notes": notes,
        },
    )
    log_activity("application_created", user["email"], f"{program_name} @ {university}")
    flash("Application added with a starter document checklist.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id))


@applications_bp.route("/<app_id>")
@login_required
@role_required("student")
def application_detail(app_id):
    """B5-P07: Application Detail Workspace."""
    user = get_current_user()
    student_id = str(user["_id"])

    sop_docs, sop_docs_map = _student_sop_docs(student_id)
    app_doc = application_db.get_application_for_student(app_id, student_id, sop_docs_map)
    if not app_doc:
        abort(404)

    budget_scenarios = _student_budget_scenarios(student_id)
    _, scholarships = _published_catalog_options()

    return render_template(
        "application_detail.html",
        app_doc=app_doc,
        statuses=APPLICATION_STATUSES,
        referee_statuses=REFEREE_STATUSES,
        offer_decisions=OFFER_DECISIONS,
        sop_docs=sop_docs,
        budget_scenarios=budget_scenarios,
        scholarships=scholarships,
    )


@applications_bp.route("/<app_id>/edit", methods=["POST"])
@login_required
@role_required("student")
def edit_application(app_id):
    user = get_current_user()
    student_id = str(user["_id"])

    scholarship_id = (request.form.get("scholarship_id") or "").strip()
    scholarship_title = (request.form.get("scholarship_title") or "").strip()
    if scholarship_id and ObjectId.is_valid(scholarship_id):
        sch = get_db().scholarships.find_one({"_id": ObjectId(scholarship_id)})
        if sch:
            scholarship_title = sch.get("title", scholarship_title)

    ok = application_db.update_application_details(
        app_id,
        student_id,
        {
            "program_name": (request.form.get("program_name") or "").strip(),
            "university": (request.form.get("university") or "").strip(),
            "country": (request.form.get("country") or "").strip(),
            "degree_level": (request.form.get("degree_level") or "").strip(),
            "intake": (request.form.get("intake") or "").strip(),
            "deadline": (request.form.get("deadline") or "").strip(),
            "portal_url": (request.form.get("portal_url") or "").strip(),
            "scholarship_id": scholarship_id,
            "scholarship_title": scholarship_title,
            "notes": (request.form.get("notes") or "").strip(),
        },
    )
    flash("Application details updated." if ok else "Could not update application.", "success" if ok else "error")
    return redirect(url_for("applications.application_detail", app_id=app_id))


@applications_bp.route("/<app_id>/status", methods=["POST"])
@login_required
@role_required("student")
def update_status(app_id):
    user = get_current_user()
    student_id = str(user["_id"])
    new_status = (request.form.get("status") or "").strip()
    ok = application_db.update_application_status(app_id, student_id, new_status)
    if ok:
        log_activity("application_status_updated", user["email"], f"{app_id} -> {new_status}")
        flash("Application status updated (student-reported).", "success")
    else:
        flash("Invalid status.", "error")
    return redirect(url_for("applications.application_detail", app_id=app_id))


@applications_bp.route("/<app_id>/archive", methods=["POST"])
@login_required
@role_required("student")
def archive_application(app_id):
    user = get_current_user()
    student_id = str(user["_id"])
    new_state = application_db.toggle_archive_application(app_id, student_id)
    if new_state is None:
        abort(404)
    flash("Application archived." if new_state else "Application restored to active.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id))


@applications_bp.route("/<app_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def delete_application(app_id):
    user = get_current_user()
    student_id = str(user["_id"])
    ok = application_db.delete_application(app_id, student_id)
    if ok:
        log_activity("application_deleted", user["email"], app_id)
        flash("Application permanently deleted.", "success")
    else:
        flash("Application not found.", "error")
    return redirect(url_for("applications.applications_list"))


# ---------- Checklist Routes ----------

@applications_bp.route("/<app_id>/checklist/add", methods=["POST"])
@login_required
@role_required("student")
def add_checklist_item(app_id):
    student_id = str(get_current_user()["_id"])
    label = (request.form.get("label") or "").strip()
    required = request.form.get("required") == "on"
    doc_type_hint = (request.form.get("doc_type_hint") or "").strip()
    if application_db.add_checklist_item(app_id, student_id, label, required, doc_type_hint):
        flash("Checklist item added.", "success")
    else:
        flash("Please enter a checklist item label.", "error")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#checklist")


@applications_bp.route("/<app_id>/checklist/<item_id>/toggle", methods=["POST"])
@login_required
@role_required("student")
def toggle_checklist_item(app_id, item_id):
    student_id = str(get_current_user()["_id"])
    application_db.toggle_checklist_item(app_id, student_id, item_id)
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#checklist")


@applications_bp.route("/<app_id>/checklist/<item_id>/link-draft", methods=["POST"])
@login_required
@role_required("student")
def link_checklist_draft(app_id, item_id):
    student_id = str(get_current_user()["_id"])
    raw = (request.form.get("draft_ref") or "").strip()
    doc_id = ""
    version_no = None
    if raw and ":" in raw:
        parts = raw.split(":", 1)
        doc_id = parts[0].strip()
        try:
            version_no = int(parts[1])
        except ValueError:
            version_no = 1
    elif raw:
        doc_id = raw

    application_db.link_checklist_draft(app_id, student_id, item_id, doc_id, version_no)
    flash("Linked document version updated.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#checklist")


@applications_bp.route("/<app_id>/checklist/<item_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def delete_checklist_item(app_id, item_id):
    student_id = str(get_current_user()["_id"])
    application_db.delete_checklist_item(app_id, student_id, item_id)
    flash("Checklist item removed.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#checklist")


# ---------- Referee Routes ----------

@applications_bp.route("/<app_id>/referees/add", methods=["POST"])
@login_required
@role_required("student")
def add_referee(app_id):
    student_id = str(get_current_user()["_id"])
    name = (request.form.get("name") or "").strip()
    role = (request.form.get("role") or "").strip()
    email = (request.form.get("email") or "").strip()
    status = (request.form.get("status") or "not_asked").strip()
    follow_up_at = (request.form.get("follow_up_at") or "").strip()

    if application_db.add_referee(app_id, student_id, name, role, email, status, follow_up_at):
        flash("Referee added." + (" Follow-up reminder scheduled." if follow_up_at else ""), "success")
    else:
        flash("Please enter the referee's name.", "error")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#referees")


@applications_bp.route("/<app_id>/referees/<ref_id>/update", methods=["POST"])
@login_required
@role_required("student")
def update_referee(app_id, ref_id):
    student_id = str(get_current_user()["_id"])
    status = (request.form.get("status") or "").strip()
    follow_up_at = (request.form.get("follow_up_at") or "").strip()
    if application_db.update_referee(app_id, student_id, ref_id, status, follow_up_at):
        flash("Referee status and follow-up updated.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#referees")


@applications_bp.route("/<app_id>/referees/<ref_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def delete_referee(app_id, ref_id):
    student_id = str(get_current_user()["_id"])
    application_db.delete_referee(app_id, student_id, ref_id)
    flash("Referee removed.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#referees")


# ---------- Milestone & Interview Routes ----------

@applications_bp.route("/<app_id>/milestones/add", methods=["POST"])
@login_required
@role_required("student")
def add_milestone(app_id):
    student_id = str(get_current_user()["_id"])
    label = (request.form.get("label") or "").strip()
    date_str = (request.form.get("date") or "").strip()
    time_str = (request.form.get("time") or "").strip()
    is_interview = request.form.get("is_interview") == "on"
    prep_notes = (request.form.get("prep_notes") or "").strip()

    if application_db.add_milestone(app_id, student_id, label, date_str, time_str, is_interview, prep_notes):
        flash("Milestone added.", "success")
    else:
        flash("Please enter a milestone label.", "error")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#milestones")


@applications_bp.route("/<app_id>/milestones/<ms_id>/toggle", methods=["POST"])
@login_required
@role_required("student")
def toggle_milestone(app_id, ms_id):
    student_id = str(get_current_user()["_id"])
    application_db.toggle_milestone(app_id, student_id, ms_id)
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#milestones")


@applications_bp.route("/<app_id>/milestones/<ms_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def delete_milestone(app_id, ms_id):
    student_id = str(get_current_user()["_id"])
    application_db.delete_milestone(app_id, student_id, ms_id)
    flash("Milestone removed.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#milestones")


# ---------- Reminder Routes ----------

@applications_bp.route("/<app_id>/reminders/add", methods=["POST"])
@login_required
@role_required("student")
def add_reminder(app_id):
    student_id = str(get_current_user()["_id"])
    text = (request.form.get("text") or "").strip()
    due_date = (request.form.get("due_date") or "").strip()
    if application_db.add_reminder(app_id, student_id, text, due_date):
        flash("Reminder added.", "success")
    else:
        flash("Please enter reminder text.", "error")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#reminders")


@applications_bp.route("/<app_id>/reminders/<rem_id>/toggle", methods=["POST"])
@login_required
@role_required("student")
def toggle_reminder(app_id, rem_id):
    student_id = str(get_current_user()["_id"])
    application_db.toggle_reminder(app_id, student_id, rem_id)
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#reminders")


@applications_bp.route("/<app_id>/reminders/<rem_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def delete_reminder(app_id, rem_id):
    student_id = str(get_current_user()["_id"])
    application_db.delete_reminder(app_id, student_id, rem_id)
    flash("Reminder removed.", "success")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#reminders")


# ---------- Offer Details & Comparison (B5-P08) ----------

@applications_bp.route("/<app_id>/offer", methods=["POST"])
@login_required
@role_required("student")
def save_offer(app_id):
    user = get_current_user()
    student_id = str(user["_id"])

    budget_id = (request.form.get("budget_scenario_id") or "").strip()
    budget_name = ""
    cost_bdt = request.form.get("cost_bdt")

    if budget_id:
        scenarios = _student_budget_scenarios(student_id)
        match = next((s for s in scenarios if s["id"] == budget_id), None)
        if match:
            budget_name = match["name"]
            if not (cost_bdt or "").strip():
                cost_bdt = str(round(match["total_bdt"]))

    ok = application_db.save_offer_details(
        app_id,
        student_id,
        {
            "funding_summary": request.form.get("funding_summary"),
            "funding_bdt": request.form.get("funding_bdt"),
            "cost_bdt": cost_bdt,
            "budget_scenario_id": budget_id,
            "budget_scenario_name": budget_name,
            "conditions": request.form.get("conditions"),
            "conditions_count": request.form.get("conditions_count"),
            "accept_by": request.form.get("accept_by"),
            "deposit_bdt": request.form.get("deposit_bdt"),
            "start_date": request.form.get("start_date"),
            "notes": request.form.get("notes"),
            "decision": request.form.get("decision"),
        },
    )
    flash("Offer details saved." if ok else "Could not save offer.", "success" if ok else "error")
    return redirect(url_for("applications.application_detail", app_id=app_id) + "#offer")


@applications_bp.route("/offers/compare", methods=["GET", "POST"])
@login_required
@role_required("student")
def offer_compare():
    """B5-P08: Side-by-Side Offer Comparison Matrix."""
    user = get_current_user()
    student_id = str(user["_id"])

    if request.method == "POST":
        app_id = (request.form.get("app_id") or "").strip()
        decision = (request.form.get("decision") or "undecided").strip()
        if application_db.update_offer_decision(app_id, student_id, decision):
            flash("Offer decision updated (student-reported).", "success")
        ids_q = request.form.get("ids", "")
        return redirect(url_for("applications.offer_compare", ids=ids_q) if ids_q else url_for("applications.offer_compare"))

    all_apps = application_db.get_applications_for_student(student_id)
    all_offers = [a for a in all_apps if not a.get("archived") and a.get("status") in OFFER_STATUS_CODES]

    ids_param = (request.args.get("ids") or "").strip()
    if ids_param:
        selected_ids = [x.strip() for x in ids_param.split(",") if x.strip()]
        compared = [a for a in all_offers if a["id"] in selected_ids]
        if not compared:
            compared = list(all_offers)
    else:
        compared = list(all_offers)

    highlights = application_db.compute_offer_highlights(compared)

    return render_template(
        "offer_compare.html",
        all_offers=all_offers,
        compared=compared,
        selected_ids=[a["id"] for a in compared],
        highlights=highlights,
        offer_decisions=OFFER_DECISIONS,
    )