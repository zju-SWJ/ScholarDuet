"""In this example each run stores one exact percentage. Failed parses count as wrong."""
import json


def check(path, text, evidence):
    row, = json.loads(text)
    correct, parsed, total = (row.get(k) for k in ("correct", "parsed", "total"))
    if not all(type(v) is int for v in (correct, parsed, total)):
        return "unknown", "missing counts"
    if not (0 <= correct <= parsed <= total and total > 0):
        return "unknown", "inconsistent counts"
    score = row.get("accuracy")
    if type(score) is not int:
        return "unknown", "expected an exact integer percentage"
    if score * total == correct * 100:
        return "clear", f"{score}% matches {correct}/{total}"
    if parsed and score * parsed == correct * 100:
        return "affected", f"{score}% matches {parsed} parsed cases, expected {correct}/{total}"
    return "unknown", "neither denominator explains the score"
