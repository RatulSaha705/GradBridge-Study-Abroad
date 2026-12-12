"""Database operations for BDT Study-Budget Planner."""

from datetime import datetime
from typing import Any
from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow
from .budget_constants import DESTINATION_CODES, MIN_DURATION_MONTHS, MAX_DURATION_MONTHS


def _validate_scenario_data(data: dict) -> list[str]:
    """Validate scenario data and return list of error messages."""
    errors = []

    name = data.get("name", "").strip()
    if not name:
        errors.append("Scenario name is required.")
    elif len(name) > 100:
        errors.append("Scenario name must be 100 characters or less.")

    destination = data.get("destination", "").strip()
    if destination not in DESTINATION_CODES:
        errors.append("Invalid destination selected.")

    try:
        duration = int(data.get("duration_months", 0))
        if duration < MIN_DURATION_MONTHS or duration > MAX_DURATION_MONTHS:
            errors.append(f"Study duration must be between {MIN_DURATION_MONTHS} and {MAX_DURATION_MONTHS} months.")
    except (ValueError, TypeError):
        errors.append("Study duration must be a valid number.")

    try:
        exchange_rate = float(data.get("exchange_rate", 0))
        if exchange_rate <= 0:
            errors.append("Exchange rate must be greater than 0.")
    except (ValueError, TypeError):
        errors.append("Exchange rate must be a valid number.")

    # Validate one-time costs
    one_time_costs = data.get("one_time_costs", []) or []
    for i, cost in enumerate(one_time_costs):
        if not cost.get("item", "").strip():
            errors.append(f"One-time cost #{i+1}: item name is required.")
        try:
            amt = float(cost.get("amount", 0))
            if amt < 0:
                errors.append(f"One-time cost #{i+1}: amount must be non-negative.")
        except (ValueError, TypeError):
            errors.append(f"One-time cost #{i+1}: amount must be a valid number.")
        currency = cost.get("currency", "BDT")
        if currency not in ["BDT", "USD", "CAD", "AUD", "EUR"]:
            errors.append(f"One-time cost #{i+1}: invalid currency.")

    # Validate recurring costs
    recurring_costs = data.get("recurring_costs", []) or []
    for i, cost in enumerate(recurring_costs):
        if not cost.get("item", "").strip():
            errors.append(f"Recurring cost #{i+1}: item name is required.")
        try:
            amt = float(cost.get("amount", 0))
            if amt < 0:
                errors.append(f"Recurring cost #{i+1}: amount must be non-negative.")
        except (ValueError, TypeError):
            errors.append(f"Recurring cost #{i+1}: amount must be a valid number.")
        period = cost.get("period", "month")
        if period not in ["month", "year"]:
            errors.append(f"Recurring cost #{i+1}: period must be 'month' or 'year'.")

    # Validate transfer fees
    transfer_fees = data.get("transfer_fees", {}) or {}
    if transfer_fees.get("enabled", False):
        try:
            percent = float(transfer_fees.get("percent", 0))
            if percent < 0:
                errors.append("Transfer fee percentage must be non-negative.")
        except (ValueError, TypeError):
            errors.append("Transfer fee percentage must be a valid number.")
        try:
            fixed = float(transfer_fees.get("fixed_bdt", 0))
            if fixed < 0:
                errors.append("Fixed transfer fee must be non-negative.")
        except (ValueError, TypeError):
            errors.append("Fixed transfer fee must be a valid number.")
        try:
            transfers = int(transfer_fees.get("transfers", 0))
            if transfers < 0:
                errors.append("Number of transfers must be non-negative.")
        except (ValueError, TypeError):
            errors.append("Number of transfers must be a valid integer.")

    # Validate funding sources
    funding_sources = data.get("funding_sources", []) or []
    for i, src in enumerate(funding_sources):
        if not src.get("source", "").strip():
            errors.append(f"Funding source #{i+1}: source name is required.")
        try:
            amt = float(src.get("amount_bdt", 0))
            if amt < 0:
                errors.append(f"Funding source #{i+1}: amount must be non-negative.")
        except (ValueError, TypeError):
            errors.append(f"Funding source #{i+1}: amount must be a valid number.")
        status = src.get("status", "estimated")
        if status not in ["confirmed", "estimated"]:
            errors.append(f"Funding source #{i+1}: status must be 'confirmed' or 'estimated'.")

    return errors


def create_scenario(student_id: ObjectId, data: dict) -> tuple[str | None, list[str]]:
    """Create a new budget scenario. Returns (scenario_id, errors)."""
    errors = _validate_scenario_data(data)
    if errors:
        return None, errors

    now = utcnow()
    doc = {
        "student_id": student_id,
        "name": data["name"].strip(),
        "destination": data["destination"],
        "duration_months": int(data["duration_months"]),
        "exchange_rate": float(data["exchange_rate"]),
        "one_time_costs": data.get("one_time_costs", []),
        "recurring_costs": data.get("recurring_costs", []),
        "transfer_fees": data.get("transfer_fees", {"enabled": False, "percent": 0, "fixed_bdt": 0, "transfers": 0}),
        "funding_sources": data.get("funding_sources", []),
        "created_at": now,
        "updated_at": now,
    }
    res = get_db().budget_scenarios.insert_one(doc)
    return str(res.inserted_id), []


def get_scenario_by_id(scenario_id: str, student_id: ObjectId) -> dict | None:
    """Get a single scenario by ID, scoped to student."""
    try:
        doc = get_db().budget_scenarios.find_one({
            "_id": ObjectId(scenario_id),
            "student_id": student_id,
        })
    except Exception:
        return None
    if doc:
        doc["id"] = str(doc["_id"])
    return doc


def get_scenarios_by_student(student_id: ObjectId) -> list[dict]:
    """Get all scenarios for a student, newest first."""
    docs = list(get_db().budget_scenarios.find({"student_id": student_id}).sort("updated_at", -1))
    for doc in docs:
        doc["id"] = str(doc["_id"])
    return docs


def update_scenario(scenario_id: str, student_id: ObjectId, data: dict) -> tuple[bool, list[str]]:
    """Update an existing scenario. Returns (success, errors)."""
    errors = _validate_scenario_data(data)
    if errors:
        return False, errors

    update_doc = {
        "name": data["name"].strip(),
        "destination": data["destination"],
        "duration_months": int(data["duration_months"]),
        "exchange_rate": float(data["exchange_rate"]),
        "one_time_costs": data.get("one_time_costs", []),
        "recurring_costs": data.get("recurring_costs", []),
        "transfer_fees": data.get("transfer_fees", {"enabled": False, "percent": 0, "fixed_bdt": 0, "transfers": 0}),
        "funding_sources": data.get("funding_sources", []),
        "updated_at": utcnow(),
    }
    result = get_db().budget_scenarios.update_one(
        {"_id": ObjectId(scenario_id), "student_id": student_id},
        {"$set": update_doc},
    )
    return result.modified_count > 0, []


def duplicate_scenario(scenario_id: str, student_id: ObjectId) -> str | None:
    """Duplicate a scenario with '(copy)' appended to name. Returns new scenario ID."""
    original = get_scenario_by_id(scenario_id, student_id)
    if not original:
        return None

    new_name = f"{original['name']} (copy)"
    # Ensure name doesn't exceed 100 chars
    if len(new_name) > 100:
        new_name = new_name[:97] + "..."

    new_doc = {
        "student_id": student_id,
        "name": new_name,
        "destination": original["destination"],
        "duration_months": original["duration_months"],
        "exchange_rate": original["exchange_rate"],
        "one_time_costs": original.get("one_time_costs", []),
        "recurring_costs": original.get("recurring_costs", []),
        "transfer_fees": original.get("transfer_fees", {"enabled": False, "percent": 0, "fixed_bdt": 0, "transfers": 0}),
        "funding_sources": original.get("funding_sources", []),
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    res = get_db().budget_scenarios.insert_one(new_doc)
    return str(res.inserted_id)


def delete_scenario(scenario_id: str, student_id: ObjectId) -> bool:
    """Delete a scenario. Returns True if deleted."""
    result = get_db().budget_scenarios.delete_one({
        "_id": ObjectId(scenario_id),
        "student_id": student_id,
    })
    return result.deleted_count > 0