"""Import one official BibTeX export. Verify registered files offline by default."""
import argparse
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urldefrag, urlsplit
from urllib.request import Request, urlopen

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


def add(path, source):
    path = Path(path).resolve()
    name = path.relative_to(Path.cwd()).as_posix()
    if path.suffix != ".bib":
        raise ValueError("Expected a .bib file")
    url, bib = export(source)
    if not isinstance(bib, str):
        raise ValueError(f"No BibTeX export at {url}")
    bib = bib.strip()
    keys = KEY.findall(bib)
    if len(keys) != 1 or not KEY.match(bib) or not bib.endswith(("}", ")")) or not re.search(r"(?i)\btitle\s*=", bib):
        raise ValueError(f"No single BibTeX entry returned by {url}")
    key = keys[0]
    config = parse_json(local(MANIFEST)) if Path(MANIFEST).exists() else {}
    files = config.setdefault("$bib", {})
    if name in files:
        check({name: files[name]}, local)
    original = path.read_bytes().decode("utf-8") if path.exists() else ""
    if name not in files and MARK in original:
        raise ValueError("Restore the existing $bib registration before adding a reference")
    taken = {k.casefold() for k in KEY.findall(original)}
    sources = [line[len(MARK):] for line in original.splitlines() if line.startswith(MARK)]
    is_doi = url.startswith("https://doi.org/")
    if any(s == url or (is_doi and s.casefold() == url.casefold()) for s in sources):
        raise ValueError(f"Already present: {url}")
    if key.casefold() in taken:
        if key.casefold() not in {k.casefold() for k in files.get(name, {})}:
            raise ValueError(f"Already present: {key} (check the existing source)")
        # Two official records can both use e.g. Author_2025. Keep every field intact.
        alias = next(f"{key}_{n}" for n in range(2, len(taken) + 2) if f"{key}_{n}".casefold() not in taken)
        start, end = KEY.match(bib).span(1)
        bib = f"% Original key: {key}\n" + bib[:start] + alias + bib[end:]
        key = alias
    updated = original + ("\n\n" if original else "") + f"{MARK}{url}\n{bib}\n"
    files[name] = inspect(updated)
    serialized = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    existed = path.exists()
    path.write_bytes(updated.encode("utf-8"))
    try:
        Path(MANIFEST).write_text(serialized, encoding="utf-8")
    except OSError:
        if existed:
            path.write_bytes(original.encode("utf-8"))
        else:
            path.unlink()
        raise
    print(f"[bib] {key} from {url}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers()
    cmd = sub.add_parser("add")
    cmd.add_argument("path", help="project-relative .bib file")
    cmd.add_argument("source", help="publication DOI, official export URL, or arXiv ID")
    args = parser.parse_args()
    try:
        if hasattr(args, "source"):
            add(args.path, args.source)
        else:
            files = parse_json(local(MANIFEST)).get("$bib")
            if not files:
                raise ValueError("No registered bibliography. Use add first.")
            check(files, local)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.error(str(exc))
