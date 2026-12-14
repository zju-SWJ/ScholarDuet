"""Generate tables and plot data, or verify them and registered claims."""
import argparse
import csv
import io
import json
import sys
from decimal import Decimal
from pathlib import Path

import paper_style


MANIFEST = "duet-paper.json"


def parse_json(text, **options):
    """Do not silently replace claims, bibliographies or measurements on merge."""
    def unique(pairs):
        obj = {}
        for name, value in pairs:
            if name in obj:
                raise ValueError(f"Duplicate JSON key: {name}")
            obj[name] = value
        return obj
    return json.loads(text, object_pairs_hook=unique, **options)


def label(text):
    escapes = {c: "\\" + c for c in "&%$#_{}"}
    escapes.update({"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"})
    return "".join(escapes.get(c, c) for c in text)


def generate(target, spec, read):
    rows = parse_json(read(spec["source"]), parse_float=Decimal)
    metrics = spec["columns"]
    digits = spec.get("digits", 2)
    if not rows or not metrics:
        raise ValueError("Expected at least one method and one metric")
    if any(type(r.get("reference", False)) is not bool for r in rows):
        raise ValueError("reference must be a boolean")
    if not isinstance(digits, int) or not 0 <= digits <= 15:
        raise ValueError("Expected 0 to 15 decimal places")
    table = []
    for row in rows:
        name = label(row["method"])
        if row.get("ours") is True and paper_style.BOLD_OWN_METHOD:
            name = r"\textbf{" + name + "}"
        table.append([name])
    eligible = [i for i, r in enumerate(rows) if not r.get("reference", False)]
    for field, mode in metrics.items():
        if mode not in ("max", "min", "none"):
            raise ValueError(f"{field}: expected max, min or none")
        values = [r[field] for r in rows]
        if any(isinstance(x, bool) or not isinstance(x, (int, float, Decimal))
               or not Decimal(str(x)).is_finite() for x in values):
            raise ValueError(f"{field}: expected finite numeric results")
        if target.endswith(".csv"):
            continue
        shown = [f"{Decimal(str(x)):.{digits}f}" for x in values]
        winners = paper_style.best_indices({i: shown[i] for i in eligible}, mode)
        for i, value in enumerate(shown):
            table[i].append(r"\textbf{" + value + "}" if i in winners else value)
    if target.endswith(".csv"):
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["method", *metrics])
        for row in rows:
            writer.writerow([row["method"], *(row[key] for key in metrics)])
        return out.getvalue()
    if not target.endswith(".tex"):
        raise ValueError(f"Expected .tex or .csv for {target}")
    return "".join(" & ".join(row) + r" \\" + "\n" for row in table)


def check(read, *, verify=False, review=False, scan=False):
    targets = parse_json(read(MANIFEST))
    claims = targets.pop("$claims", {})
    if scan or "$impact" in targets:
        import impact
        issues = targets.pop("$impact", None)
        impact.check(issues, {k: v for k, v in targets.items() if k != "$bib"},
                     claims, claim_source if read is local else read, scan=scan)
        if scan:
            return
    if "$bib" in targets:
        import check_bib
        check_bib.check(targets.pop("$bib"), read)
    for target, spec in targets.items():
        if read(target) != generate(target, spec, read):
            raise SystemExit(f"[paper] {target} differs from {spec['source']}. Regenerate it.")
        print(f"[paper] OK {target}")
    if claims != {}:
        import paper_claims
        paper_claims.check(claims, claim_source if read is local else read, verify=verify, review=review)


def local(path):
    return Path(path).read_text(encoding="utf-8")


def claim_source(path):
    source = Path(path).resolve()
    source.relative_to(Path.cwd())
    return source.read_bytes().decode("utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--verify-impact", action="store_true", help="Run trusted local history checks only")
    mode.add_argument("--verify-claims", action="store_true", help="Run trusted local Python claim checks")
    mode.add_argument("--review-claims", action="store_true", help="Send pending interpretive claims and evidence to Codex and Gemini")
    mode.add_argument("--emit", help="print a registered .tex or .csv to stdout instead of checking")
    args = ap.parse_args()
    if args.emit:
        spec = parse_json(local(MANIFEST))[args.emit]
        sys.stdout.write(generate(args.emit, spec, local))
    else:
        check(local, verify=args.verify_claims, review=args.review_claims, scan=args.verify_impact)
