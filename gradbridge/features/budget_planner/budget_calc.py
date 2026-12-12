"""Calculation functions for BDT Study-Budget Planner."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any


def _to_decimal(value: Any) -> Decimal:
    """Safely convert a value to Decimal."""
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


def calculate_one_time_bdt(one_time_costs: list[dict], exchange_rate: Decimal) -> Decimal:
    """Calculate total one-time costs in BDT."""
    total = Decimal("0")
    for cost in one_time_costs:
        amount = _to_decimal(cost.get("amount", 0))
        currency = cost.get("currency", "BDT")
        if currency == "BDT":
            total += amount
        else:
            total += amount * exchange_rate
    return total


def calculate_recurring_bdt(recurring_costs: list[dict], duration_months: int, exchange_rate: Decimal) -> Decimal:
    """Calculate total recurring costs in BDT."""
    total = Decimal("0")
    duration = Decimal(str(duration_months))
    for cost in recurring_costs:
        amount = _to_decimal(cost.get("amount", 0))
        period = cost.get("period", "month")
        if period == "month":
            total += amount * duration * exchange_rate
        elif period == "year":
            total += amount * (duration / Decimal("12")) * exchange_rate
    return total


def calculate_transfer_fees_bdt(
    one_time_bdt: Decimal,
    recurring_bdt: Decimal,
    transfer_fees: dict | None,
) -> Decimal:
    """Calculate transfer/bank fees in BDT."""
    if not transfer_fees or not transfer_fees.get("enabled", False):
        return Decimal("0")

    percent = _to_decimal(transfer_fees.get("percent", 0))
    fixed_bdt = _to_decimal(transfer_fees.get("fixed_bdt", 0))
    transfers = _to_decimal(transfer_fees.get("transfers", 0))

    base = one_time_bdt + recurring_bdt
    fee_percent = (percent / Decimal("100")) * base
    fee_fixed = fixed_bdt * transfers
    return fee_percent + fee_fixed


def calculate_funding_bdt(funding_sources: list[dict]) -> tuple[Decimal, Decimal, Decimal]:
    """Calculate confirmed, estimated, and total funding in BDT.
    Returns (confirmed_bdt, estimated_bdt, total_bdt)."""
    confirmed = Decimal("0")
    estimated = Decimal("0")
    for src in funding_sources:
        amount = _to_decimal(src.get("amount_bdt", 0))
        status = src.get("status", "estimated")
        if status == "confirmed":
            confirmed += amount
        else:
            estimated += amount
    return confirmed, estimated, confirmed + estimated


def calculate_budget_scenario(scenario: dict) -> dict:
    """Compute all derived fields for a budget scenario.
    Returns a dict with all calculated values."""
    exchange_rate = _to_decimal(scenario.get("exchange_rate", 0))
    duration_months = int(scenario.get("duration_months", 1))

    one_time_costs = scenario.get("one_time_costs", []) or []
    recurring_costs = scenario.get("recurring_costs", []) or []
    transfer_fees = scenario.get("transfer_fees", {}) or {}
    funding_sources = scenario.get("funding_sources", []) or []

    one_time_bdt = calculate_one_time_bdt(one_time_costs, exchange_rate)
    recurring_bdt = calculate_recurring_bdt(recurring_costs, duration_months, exchange_rate)
    transfer_fees_bdt = calculate_transfer_fees_bdt(one_time_bdt, recurring_bdt, transfer_fees)

    total_costs_bdt = one_time_bdt + recurring_bdt + transfer_fees_bdt

    confirmed_funding_bdt, estimated_funding_bdt, total_funding_bdt = calculate_funding_bdt(funding_sources)

    remaining_gap = max(Decimal("0"), total_costs_bdt - total_funding_bdt)
    worst_case_gap = max(Decimal("0"), total_costs_bdt - confirmed_funding_bdt)
    monthly_avg = total_costs_bdt / Decimal(str(duration_months)) if duration_months > 0 else Decimal("0")

    return {
        "one_time_bdt": one_time_bdt,
        "recurring_bdt": recurring_bdt,
        "transfer_fees_bdt": transfer_fees_bdt,
        "total_costs_bdt": total_costs_bdt,
        "confirmed_funding_bdt": confirmed_funding_bdt,
        "estimated_funding_bdt": estimated_funding_bdt,
        "total_funding_bdt": total_funding_bdt,
        "remaining_gap": remaining_gap,
        "worst_case_gap": worst_case_gap,
        "monthly_avg": monthly_avg,
    }


def format_bdt(amount: Decimal) -> str:
    """Format a Decimal amount as Bangladeshi Taka with proper grouping.
    Uses grouping: last 3 digits, then groups of 2 (e.g., 42,50,000 / 1,02,40,000).
    Also adds compact short forms (L = lakh, cr = crore)."""
    # Round to nearest integer
    amount = amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    if amount < 0:
        return f"-৳ {format_bdt(-amount)}"

    # Convert to integer for grouping
    n = int(amount)
    if n == 0:
        return "৳ 0"

    s = str(n)

    # Group: last 3, then groups of 2 from the left
    # e.g., 4250000 -> 42,50,000
    # e.g., 10240000 -> 1,02,40,000
    if len(s) <= 3:
        grouped = s
    else:
        # Take last 3 digits
        last3 = s[-3:]
        remaining = s[:-3]
        # Group remaining in pairs from right
        parts = []
        while len(remaining) > 2:
            parts.insert(0, remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            parts.insert(0, remaining)
        grouped = ",".join(parts + [last3])

    # Compact short forms
    crore = Decimal("10000000")
    lakh = Decimal("100000")

    if amount >= crore:
        cr = (amount / crore).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"৳ {grouped}  ({cr} cr)"
    elif amount >= lakh:
        l = (amount / lakh).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"৳ {grouped}  ({l} L)"

    return f"৳ {grouped}"


def format_bdt_compact(amount: Decimal) -> str:
    """Format BDT with compact notation (L/cr) for display in tight spaces."""
    amount = amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    if amount < 0:
        return f"-{format_bdt_compact(-amount)}"

    crore = Decimal("10000000")
    lakh = Decimal("100000")

    if amount >= crore:
        cr = (amount / crore).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # Remove trailing .00
        cr_str = str(cr).rstrip("0").rstrip(".")
        return f"৳ {cr_str} cr"
    elif amount >= lakh:
        l = (amount / lakh).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        l_str = str(l).rstrip("0").rstrip(".")
        return f"৳ {l_str} L"

    return format_bdt(amount)