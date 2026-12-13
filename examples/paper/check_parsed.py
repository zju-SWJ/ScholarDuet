"""Recompute the example's two linked statements for a test of 100 questions."""
from decimal import Decimal
import json


def check(item):
    rows = json.loads(item["evidence"]["results.json"], parse_float=Decimal)
    row = next(r for r in rows if r["method"] == "Proposed")
    correct, parsed = row["accuracy"], row["parsed"]
    if not 0 < parsed <= 100 or not 0 <= correct <= parsed:
        return False
    rate = Decimal(correct) * 100 / Decimal(parsed)
    return item["quote"] == (
        f"The proposed method answers {correct:g} of the {parsed:g} parsed questions correctly. "
        f"Reporting only those cases would give an accuracy of {rate:.1f}\\%.")
