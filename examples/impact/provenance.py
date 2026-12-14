"""Compare a recorded input digest with the archived file and its required version."""
import hashlib
import json


def check(path, text, evidence):
    run = json.loads(text)
    if not run.get("input_sha256"):
        return "unknown", "no record of the input actually used"
    source = evidence(run["input_path"])
    if hashlib.sha256(source.encode()).hexdigest() != run["input_sha256"]:
        return "unknown", "archive does not match the recorded input"
    data = json.loads(source)
    if not data.get("version") or not run.get("required_version"):
        return "unknown", "missing version"
    if data["version"] != run["required_version"]:
        return "affected", "used a different input version"
    return "clear", "input and required version match"
