"""A project-specific fact, kept out of ScholarDuet's generic checker."""
from decimal import Decimal
import json
import re


def check(item):
    rows = json.loads(item["evidence"]["results.json"], parse_float=Decimal)
    scores = {row["method"]: row["accuracy"] for row in rows}
    # Match this project's comparison format, without hard-coding the winner.
    match = re.fullmatch(r"(.+) leads (.+) by (\d+(?:\.\d+)?) percentage points\.", item["quote"])
    if not match:
        return False
    winner, other, gap = match.groups()
    return Decimal(gap) > 0 and scores[winner] - scores[other] == Decimal(gap)
