"""ERP-side reference data (the ERP keeps its own copy, as legacy systems do)."""

LEGAL_FORMS = {
    "LLC": "Limited Liability Company",
    "SOLE": "Sole Establishment",
    "BRANCH": "Branch of Foreign Company",
}

ACTIVITY_CODES = {
    "4711",
    "4719",
    "4630",
    "5229",
    "5210",
    "6201",
    "6311",
    "7020",
    "7310",
    "5610",
    "6419",
    "6612",
    "8610",
    "8549",
}

STATUSES = ("Pending", "Under Review", "Approved", "Rejected")
