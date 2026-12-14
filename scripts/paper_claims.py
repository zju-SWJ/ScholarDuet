"""Bind a registered passage to its evidence. Git checks receipts, never project code."""
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import runpy
import tempfile


def tex_text(raw):
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    raw = re.sub(r"(?m)^[ \t]*%[^\n]*", "\f", raw)
    # An even number of backslashes before % leaves it free to start a comment.
    return re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", raw)


def display_names(text, preamble):
    for name, value in re.findall(r"\\newcommand\{(\\\w+)\}\{\\textup\{([^{}]+)\}\}", preamble):
        macro = re.compile(re.escape(name) + r"(?![A-Za-z])(?:\{\})?")
        text = macro.sub(lambda _: value, text)
    return text


def body_start(src):
    header = src.rfind(r"\end{abstract}")
    return re.compile(r"\\section\*?\s*(?:\[[^\]]*\])?\s*\{").search(src, max(0, header))


def passage(source, quote):
    """One unique excerpt, with the surrounding paragraph as review context."""
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    needle = " ".join(quote.split())
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n[ \t]*\n", source)]
    hits = [p for p in paragraphs if needle in p]
    if not needle or len(hits) != 1 or hits[0].find(needle) != hits[0].rfind(needle):
        raise ValueError(f"expected a unique quotation: {needle!r}")
    return hits[0]


def evidence_paths(spec):
    """Check declared reading records locally. Never fetch papers or repositories."""
    paths = spec.get("evidence", [])
    if not isinstance(paths, list) or (not paths and "literature" not in spec):
        raise ValueError("expected a nonempty evidence list")
    if "literature" not in spec:
        return paths
    sources = spec["literature"]
    if not isinstance(sources, list) or not sources or "check" in spec:
        raise ValueError("literature requires reading records and semantic review, without check")

    def filled(record, fields):
        return isinstance(record, dict) and all(
            isinstance(record.get(k), str) and record[k].strip() for k in fields)

    for source in sources:
        if not filled(source, ("paper", "at", "finding")):
            raise ValueError("literature needs paper, body location (at) and finding")
        location = source["at"].strip().casefold()
        abstract_only = re.fullmatch(r"(?:abstract|摘要)(?:[\s(（,，]*(?:p\.?|page|第)\s*\d+\s*页?[)）]?)?", location)
        if source.get("read") != "full" or abstract_only:
            raise ValueError("literature requires full text and a body or appendix location")
        code = source.get("code")
        if code not in ("unavailable", "not-applicable") and not filled(code, ("revision", "path")):
            raise ValueError("literature needs code revision and path, unavailable or not-applicable")
    return paths


def packet(name, spec, read):
    doc, quote, paths = spec["file"], spec["quote"], evidence_paths(spec)
    if set(spec) - {"file", "quote", "evidence", "check", "literature", "scope"}:
        raise ValueError("unknown claim field")
    for path in [doc, *paths] + ([spec["check"]] if "check" in spec else []):
        if not path or Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError(f"expected a project-relative path: {path!r}")
    source = read(doc)
    if Path(doc).suffix.lower() == ".tex":
        source = tex_text(source)
    item = dict(name=name, file=doc, quote=quote, paragraph=passage(source, quote),
                evidence={path: read(path) for path in paths})
    # A self-contained fact may opt out of surrounding prose. Keep existing
    # checkers bound to the whole paragraph, including any displayed names.
    if "scope" in spec:
        if spec["scope"] != "quote" or "check" not in spec:
            raise ValueError("scope must be quote and requires a numeric check")
        phrase = " ".join(quote.split())
        if not re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", item["paragraph"]):
            raise ValueError("quote must not cut through a word")
        item["paragraph"] = phrase
    if Path(doc).suffix.lower() == ".tex":
        start = body_start(source)
        preamble = source[:start.start()] if start else source
        shown = display_names(item["paragraph"], preamble)
        if shown != item["paragraph"]:
            item["display_paragraph"] = shown
    if "literature" in spec:
        item["literature"] = spec["literature"]
    return item


def check(claims, read, *, verify=False):
    """Verify deterministic claims locally. Return evidence for the overall paper review."""
    if not isinstance(claims, dict):
        raise SystemExit("[claims] expected a mapping of claim IDs to specifications")
    pending = []
    interpretive = []
    read = cache(read)
    for name, spec in claims.items():
        try:
            item = packet(name, spec, read)
            script = spec.get("check")
            if "check" not in spec:
                interpretive.append(item)
                continue
            code = read(script)
            payload = json.dumps([item, script, code], ensure_ascii=False)
            key = hashlib.sha256(payload.encode()).hexdigest()
            receipt = Path.home() / ".cache/scholar-duet/claims" / (key + ".json")
            record = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else {}
            if verify:
                # Recheck even cached results. A failed rerun must invalidate its receipt.
                receipt.unlink(missing_ok=True)
                with tempfile.TemporaryDirectory() as tmp:
                    checker = Path(tmp) / "check.py"
                    checker.write_text(code, encoding="utf-8")
                    try:
                        confirmed = runpy.run_path(str(checker))["check"](item)
                    except SystemExit as exc:
                        raise ValueError(f"{script} exited without confirmation") from exc
                    if confirmed is not True:
                        raise ValueError(f"{script} did not confirm the claim")
                receipt.parent.mkdir(parents=True, exist_ok=True)
                receipt.write_text(json.dumps(dict(key=key, checked=True)), encoding="utf-8")
                print(f"[claims] OK {name}")
            elif record.get("key") != key or record.get("checked") is not True:
                pending.append(f"{name} ({item['file']}): run paper_data.py --verify-claims")
            else:
                print(f"[claims] current {name}")
        except Exception as exc:
            raise SystemExit(f"[claims] {name}: {exc or type(exc).__name__}") from exc
    if pending:
        raise SystemExit("[claims] unverified or changed evidence:\n" + "\n".join(pending))
    if interpretive:
        print(f"[claims] {len(interpretive)} 处解释性结论已定位，内容随论文整体复核")
    return interpretive
