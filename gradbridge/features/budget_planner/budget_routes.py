"""Routes for BDT Study-Budget Planner."""

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, abort
from bson import ObjectId
from ...auth_utils import login_required, role_required, get_current_user, log_activity
from .budget_db import (
    create_scenario,
    get_scenario_by_id,
    get_scenarios_by_student,
    update_scenario,
    duplicate_scenario,
    delete_scenario,
)
from .budget_calc import calculate_budget_scenario, format_bdt
from .budget_constants import APPROVED_DESTINATIONS, DESTINATION_CURRENCY, DESTINATION_CARD_IMAGES, ADD_SCENARIO_IMAGE

budget_bp = Blueprint(
    "budget",
    __name__,
    url_prefix="/budget",
    template_folder="frontend",
)


@budget_bp.route("/")
@login_required
@role_required("student")
def budget_list():
    """B4-P09: List all budget scenarios with gap comparison bars and destination cards."""
    user = get_current_user()
    student_id = ObjectId(user["_id"])
    scenarios = get_scenarios_by_student(student_id)

    # Enrich scenarios with calculated fields
    enriched = []
    for s in scenarios:
        calc = calculate_budget_scenario(s)
        s.update(calc)
        enriched.append(s)

    return render_template(
        "budget_list.html",
        scenarios=enriched,
        destinations=APPROVED_DESTINATIONS,
        destination_currency=DESTINATION_CURRENCY,
        card_images=DESTINATION_CARD_IMAGES,
        add_scenario_image=ADD_SCENARIO_IMAGE,
        format_bdt=format_bdt,
    )


@budget_bp.route("/new", methods=["GET", "POST"])
@login_required
@role_required("student")
def budget_new():
    """Create a new budget scenario."""
    user = get_current_user()
    student_id = ObjectId(user["_id"])

    if request.method == "POST":
        data = _parse_form_data(request.form)
        scenario_id, errors = create_scenario(student_id, data)
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "budget_editor.html",
                scenario=data,
                destinations=APPROVED_DESTINATIONS,
                destination_currency=DESTINATION_CURRENCY,
                is_new=True,
            ), 400

        log_activity("budget_scenario_created", user["email"], scenario_id)
        flash("Budget scenario created successfully.", "success")
        return redirect(url_for("budget.budget_list"))

    # GET - show empty editor
    return render_template(
        "budget_editor.html",
        scenario={},
        destinations=APPROVED_DESTINATIONS,
        destination_currency=DESTINATION_CURRENCY,
        is_new=True,
    )


@budget_bp.route("/<scenario_id>", methods=["GET", "POST"])
@login_required
@role_required("student")
def budget_edit(scenario_id):
    """Edit an existing budget scenario."""
    user = get_current_user()
    student_id = ObjectId(user["_id"])

    scenario = get_scenario_by_id(scenario_id, student_id)
    if not scenario:
        abort(404)

    if request.method == "POST":
        data = _parse_form_data(request.form)
        data["id"] = scenario_id  # keep ID for template
        success, errors = update_scenario(scenario_id, student_id, data)
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "budget_editor.html",
                scenario=data,
                destinations=APPROVED_DESTINATIONS,
                destination_currency=DESTINATION_CURRENCY,
                is_new=False,
            ), 400

        log_activity("budget_scenario_updated", user["email"], scenario_id)
        flash("Budget scenario updated successfully.", "success")
        return redirect(url_for("budget.budget_list"))

    # GET - show editor with existing data
    return render_template(
        "budget_editor.html",
        scenario=scenario,
        destinations=APPROVED_DESTINATIONS,
        destination_currency=DESTINATION_CURRENCY,
        is_new=False,
    )


@budget_bp.route("/<scenario_id>/duplicate", methods=["POST"])
@login_required
@role_required("student")
def budget_duplicate(scenario_id):
    """Duplicate a budget scenario."""
    user = get_current_user()
    student_id = ObjectId(user["_id"])

    new_id = duplicate_scenario(scenario_id, student_id)
    if not new_id:
        flash("Scenario not found.", "error")
        return redirect(url_for("budget.budget_list"))

    log_activity("budget_scenario_duplicated", user["email"], new_id)
    flash("Scenario duplicated successfully.", "success")
    return redirect(url_for("budget.budget_edit", scenario_id=new_id))


@budget_bp.route("/<scenario_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def budget_delete(scenario_id):
    """Delete a budget scenario."""
    user = get_current_user()
    student_id = ObjectId(user["_id"])

    success = delete_scenario(scenario_id, student_id)
    if not success:
        flash("Scenario not found.", "error")
    else:
        log_activity("budget_scenario_deleted", user["email"], scenario_id)
        flash("Scenario deleted.", "success")
    return redirect(url_for("budget.budget_list"))


def _parse_form_data(form) -> dict:
    """Parse form data into structured scenario dict."""
    # Basic fields
    data = {
        "name": form.get("name", "").strip(),
        "destination": form.get("destination", "").strip(),
        "duration_months": form.get("duration_months", ""),
        "exchange_rate": form.get("exchange_rate", ""),
        "one_time_costs": [],
        "recurring_costs": [],
        "transfer_fees": {
            "enabled": form.get("transfer_fees_enabled") == "on",
            "percent": form.get("transfer_fees_percent", "0"),
            "fixed_bdt": form.get("transfer_fees_fixed_bdt", "0"),
            "transfers": form.get("transfer_fees_transfers", "0"),
        },
        "funding_sources": [],
    }

    # Parse one-time costs (dynamic rows)
    item_keys = [k for k in form.keys() if k.startswith("one_time_item_")]
    indices = set()
    for k in item_keys:
        parts = k.split("_")
        if len(parts) >= 4:
            indices.add(parts[3])

    for idx in sorted(indices, key=int):
        item = form.get(f"one_time_item_{idx}", "").strip()
        amount = form.get(f"one_time_amount_{idx}", "")
        currency = form.get(f"one_time_currency_{idx}", "BDT")
        if item or amount:
            data["one_time_costs"].append({
                "item": item,
                "amount": amount,
                "currency": currency,
            })

    # Parse recurring costs
    item_keys = [k for k in form.keys() if k.startswith("recurring_item_")]
    indices = set()
    for k in item_keys:
        parts = k.split("_")
        if len(parts) >= 4:
            indices.add(parts[3])

    for idx in sorted(indices, key=int):
        item = form.get(f"recurring_item_{idx}", "").strip()
        amount = form.get(f"recurring_amount_{idx}", "")
        period = form.get(f"recurring_period_{idx}", "month")
        if item or amount:
            data["recurring_costs"].append({
                "item": item,
                "amount": amount,
                "period": period,
            })

    # Parse funding sources
    item_keys = [k for k in form.keys() if k.startswith("funding_source_")]
    indices = set()
    for k in item_keys:
        parts = k.split("_")
        if len(parts) >= 3:
            indices.add(parts[2])

    for idx in sorted(indices, key=int):
        source = form.get(f"funding_source_{idx}", "").strip()
        amount = form.get(f"funding_amount_{idx}", "")
        status = form.get(f"funding_status_{idx}", "estimated")
        if source or amount:
            data["funding_sources"].append({
                "source": source,
                "amount_bdt": amount,
                "status": status,
            })

    return data