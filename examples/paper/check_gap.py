"""A project-specific fact, kept out of ScholarDuet's generic checker."""
from decimal import Decimal
import json


def check(item):
    rows = json.loads(item["evidence"]["results.json"], parse_float=Decimal)
    scores = {row["method"]: row["accuracy"] for row in rows}
    gap = scores["Baseline"] - scores["Proposed"]
    return gap > 0 and item["quote"] == f"Under the stated rule, Baseline leads Proposed by {gap:g} percentage points."
