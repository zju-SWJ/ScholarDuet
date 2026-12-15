"""Import official BibTeX or normalize citation keys. Verify registered files offline by default."""
import argparse
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urldefrag, urlsplit
from urllib.request import Request, urlopen

from bib_keys import available, base_key, entries, identifiers, plan, rewrite_bib, rewrite_tex, signature
from paper_data import MANIFEST, local, parse_json


def fetch(url, accept="*/*"):
    with urlopen(Request(url, headers={"Accept": accept}), timeout=20) as response:
        return response.read().decode("utf-8-sig").strip()


def export(source):
    """Return the actual source and its export, never synthesize citation fields."""
    source = urldefrag(source.strip()).url
    if source.lower().startswith("https://doi.org/"):
        source = unquote(urlsplit(source).path[1:])
    source = re.sub(r"^(?:doi:)?10\.48550/arxiv\.", "arxiv:", source, flags=re.I)
    doi = re.fullmatch(r"(?:doi:)?(10\.\d{4,9}/\S+)", source, re.I)
    if doi:
        url = "https://doi.org/" + quote(doi[1], safe="/:()")
        return url, fetch(url, "application/x-bibtex")

    arxiv = re.fullmatch(r"(?:https://arxiv\.org/(?:abs|bibtex)/|arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?", source, re.I)
    if arxiv:
        page = fetch("https://arxiv.org/abs/" + arxiv[1])
        if f'name="citation_arxiv_id" content="{arxiv[1]}"' not in page:
            raise ValueError("Cannot read arXiv publication metadata")
        for published in re.findall(r'data-doi="(10\.[^"]+)"', page):
            if not published.lower().startswith("10.48550/arxiv."):
                return export(unescape(published))
        if re.search(r"Journal\s+reference:", unescape(page), re.I):
            raise ValueError("Journal reference found. Supply the publication DOI or official export")
        url = "https://arxiv.org/bibtex/" + arxiv[1]
        return url, fetch(url)

    site = urlsplit(source)
    if site.scheme == "https":
        if site.netloc == "openreview.net" and site.path == "/forum" and re.fullmatch(r"id=[\w-]+", site.query):
            data = json.loads(fetch("https://api2.openreview.net/notes?" + site.query))
            if not data.get("notes"):
                raise ValueError("OpenReview export unavailable. Supply a publication DOI or another official source")
            bib = data["notes"][0]["content"]["_bibtex"]
            return "https://openreview.net/forum?" + site.query, bib["value"] if isinstance(bib, dict) else bib
        if site.netloc == "proceedings.mlr.press":
            match = re.search(r'<code[^>]*id="bibtex"[^>]*>(.*?)</code>', fetch(source), re.S)
            if match:
                return source, unescape(match[1])
        if site.netloc in {"aclanthology.org", "papers.nips.cc", "proceedings.neurips.cc"} and site.path.endswith(".bib"):
            return source, fetch(source)
    raise ValueError("Supply a DOI, official BibTeX source (see references/paper.md) or arXiv ID")


MARK = "% ScholarDuet source: "
KEY = re.compile(r"(?im)^\s*@[a-z]+\s*[{(]\s*([^,\s{}]+)\s*,")


def digest(text):
    return hashlib.sha256(text.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def inspect(text):
    # Leave the pre-existing bibliography in place without claiming it was verified.
    before, *blocks = re.split(r"(?m)^" + re.escape(MARK), text)
    stamps = {"$existing": digest(before)} if before.strip() else {}
    for block in blocks:
        keys = KEY.findall(block)
        if len(keys) != 1 or keys[0] in stamps:
            raise ValueError("Expected one unique citation key per imported block")
        stamps[keys[0]] = digest(block)
    return stamps


def check(files, read):
    for path, expected in files.items():
        actual = inspect(read(path))
        if actual != expected:
            changed = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
            raise ValueError(f"{path}: BibTeX changed ({', '.join(changed)}). Restore the original export.")
        legacy = "$existing" in actual
        print(f"[bib] {path}: {len(actual) - legacy} imports match" +
              (" (older entries not source-verified)" if legacy else ""))


def load(path):
    path = Path(path).resolve()
    name = path.relative_to(Path.cwd()).as_posix()
    if path.suffix != ".bib":
        raise ValueError("Expected a .bib file")
    config = parse_json(local(MANIFEST)) if Path(MANIFEST).exists() else {}
    files = config.setdefault("$bib", {})
    original = path.read_bytes().decode("utf-8") if path.exists() else ""
    if name in files:
        check({name: files[name]}, local)
    elif MARK in original:
        raise ValueError("Restore the existing $bib registration before editing a reference")
    return name, config, original, list(entries(original, MARK))


def save(config, edits):
    edits[Path(MANIFEST)] = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    backups = {}
    try:
        for path, text in edits.items():
            if path.is_symlink():
                raise ValueError(f"Refusing to overwrite symlink: {path}")
            backups[path] = path.read_bytes() if path.exists() else None
            path.write_bytes(text.encode("utf-8"))
    except (OSError, ValueError):
        for path, data in reversed(backups.items()):
            if data is None:
                path.unlink(missing_ok=True)
            elif path.read_bytes() != data:
                path.write_bytes(data)
        raise


def add(path, source):
    name, config, original, records = load(path)
    url, bib = export(source)
    if not isinstance(bib, str):
        raise ValueError(f"No BibTeX export at {url}")
    bib = bib.strip()
    imported = list(entries(bib, MARK))
    if len(imported) != 1 or not KEY.match(bib) or not bib.endswith(("}", ")")):
        raise ValueError(f"No single BibTeX entry returned by {url}")
    item = imported[0]
    item.source = url
    ids = identifiers(item, source.strip())
    matches = [old.key for old in records if identifiers(old) & ids]
    if len(matches) > 1:
        raise ValueError(f"Multiple keys for {url}: {', '.join(matches)}")
    if matches:
        print(f"[bib] {matches[0]} already present for {url}")
        return matches[0]
    base = base_key(item)
    if not base:
        raise ValueError(f"Need literal author, year and title at {url}")
    sig = signature(item)
    for old in records:
        if signature(old) == sig:
            print(f"[bib] possible duplicate: {old.key} and {url} (different or missing IDs)")
    key = available(base, {old.key.casefold() for old in records})
    if key != item.key:
        bib = f"% Original key: {item.key}\n" + rewrite_bib(bib, imported, {item.key: key})
    updated = original + ("\n\n" if original else "") + f"{MARK}{url}\n{bib}\n"
    config["$bib"][name] = inspect(updated)
    save(config, {Path(name): updated})
    print(f"[bib] {key} from {url}")
    return key


def clean(path, tex_dir=".", *, apply=False):
    name, config, original, records = load(path)
    if not records:
        raise ValueError(f"No entries in {name}")
    root = Path(tex_dir).resolve().relative_to(Path.cwd())
    if not root.is_dir():
        raise ValueError(f"Missing paper directory: {root}")
    sources = [p for p in sorted(root.rglob("*"))
               if p.suffix in (".tex", ".bib") and not p.name.endswith(".orig.tex")
               and not any(part.startswith(".") for part in p.parts)]
    other = []
    for p in sources:
        if p.suffix == ".bib" and p != Path(name):
            other.extend(entries(local(p), MARK))
    changes = plan(records, {e.key.casefold() for e in other})
    if not changes:
        print("[bib] No keys to change")
        return {}
    for old, new in changes.items():
        print(f"[bib] {old} -> {new}")
    # Key-bearing fields would also need editing. Do not mutate export fields.
    for item in records + other:
        for field in ("crossref", "xref", "xdata", "related", "entryset"):
            if field in item.fields:
                value = item.fields[field]
                if not value or changes.keys() & set(re.split(r"\s*,\s*", value)):
                    raise ValueError(f"Check {field} in {item.key} before renaming")
    updated = rewrite_bib(original, records, changes)
    edits = {Path(name): updated}
    config["$bib"][name] = inspect(updated)
    for p in sources:
        if p.suffix != ".tex":
            continue
        text = p.read_bytes().decode("utf-8")
        revised = rewrite_tex(text, changes)
        if revised != text:
            edits[p] = revised
            print(f"[bib] citations: {p}")
    for claim in config.get("$claims", {}).values():
        if Path(claim["file"]) in edits and claim["file"].endswith(".tex"):
            from paper_claims import passage, tex_text
            claim["quote"] = rewrite_tex(claim["quote"], changes)
            passage(tex_text(edits[Path(claim["file"])]), claim["quote"])
            print("[bib] Recheck affected claims with paper_data.py --verify-claims")
    if apply:
        save(config, edits)
        print(f"[bib] Updated {len(changes)} keys and {MANIFEST}")
        print("[bib] Rebuild the bibliography and paper. Citation order and year suffixes can change.")
    else:
        print("[bib] Preview only. Use --apply to write changes.")
    return changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    cmd = sub.add_parser("add")
    cmd.add_argument("path", help="project-relative .bib file")
    cmd.add_argument("source", help="publication DOI, official export URL, or arXiv ID")
    cmd = sub.add_parser("clean", help="preview citation key changes in an existing paper")
    cmd.add_argument("path", help="project-relative .bib file")
    cmd.add_argument("--tex-dir", default=".", help="scan this paper directory recursively (default: project root)")
    cmd.add_argument("--apply", action="store_true", help="write updated keys, citations and fingerprints")
    args = parser.parse_args()
    try:
        if args.command == "clean":
            clean(args.path, args.tex_dir, apply=args.apply)
        elif args.command == "add":
            add(args.path, args.source)
        else:
            files = parse_json(local(MANIFEST)).get("$bib")
            if not files:
                raise ValueError("No registered bibliography. Use add first.")
            check(files, local)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.error(str(exc))
