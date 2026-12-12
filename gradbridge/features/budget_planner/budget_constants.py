"""Constants for BDT Study-Budget Planner."""

APPROVED_DESTINATIONS = [
    {"code": "USA", "currency": "USD", "label": "United States"},
    {"code": "Canada", "currency": "CAD", "label": "Canada"},
    {"code": "Australia", "currency": "AUD", "label": "Australia"},
    {"code": "Germany", "currency": "EUR", "label": "Germany"},
]

DESTINATION_CODES = [d["code"] for d in APPROVED_DESTINATIONS]
DESTINATION_CURRENCY = {d["code"]: d["currency"] for d in APPROVED_DESTINATIONS}
DESTINATION_LABEL = {d["code"]: d["label"] for d in APPROVED_DESTINATIONS}

MIN_DURATION_MONTHS = 1
MAX_DURATION_MONTHS = 72

VALID_PERIODS = ["month", "year"]
VALID_FUNDING_STATUSES = ["confirmed", "estimated"]
VALID_COST_CURRENCIES = ["BDT", "USD", "CAD", "AUD", "EUR"]

DESTINATION_CARD_IMAGES = {
    "USA": "images/Module-2/b4-budget-scenario-card-usa.jpg",
    "Canada": "images/Module-2/b4-budget-scenario-card-canada.jpg",
    "Australia": "images/Module-2/b4-budget-scenario-card-australia.jpg",
    "Germany": "images/Module-2/b4-budget-scenario-card-germany.jpg",
}

ADD_SCENARIO_IMAGE = "images/Module-2/b4-budget-scenario-card-australia.jpg"