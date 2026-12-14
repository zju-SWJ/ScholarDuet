"""Look up or save a project's local literature notes. No network or review calls."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import paper_claims


def index_path():
    result = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                            encoding="utf-8")
    root = Path(result.stdout.rstrip("\n")).resolve() if not result.returncode else Path.cwd()
    key = hashlib.sha256(str(root).encode()).hexdigest()
    return Path.home() / ".local/share/scholar-duet/readings" / (key + ".jsonl")


def records(path):
    """Keep the latest consolidated note per paper version, preserving the journal."""
    index = {}
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                index[row["id"], row["version"]] = row["note"]
    return index


def lookup(index, paper, version, revision=None):
    note = index.get((paper, version))
    if not note:
        versions = [v for key, v in index if key == paper]
        return dict(status="other-version" if versions else "unseen", versions=versions)
    status = "full-text-recorded" if note["read"] == "full" else "incomplete"
    result = dict(status=status, note=note)
    if revision:
        code = note.get("code")
        result["code_matches"] = isinstance(code, dict) and code.get("revision") == revision
    return result


def save(path, paper, version, note):
    if not isinstance(note, dict) or note.get("read") not in ("abstract", "partial", "full"):
        raise ValueError("expected read: abstract, partial or full")
    if not all(isinstance(note.get(k), str) and note[k].strip() for k in ("at", "finding")):
        raise ValueError("include a location (at) and a finding")
    note["paper"] = f"{paper} {version}"
    if note["read"] == "full":
        paper_claims.evidence_paths({"literature": [note]})
    old = records(path).get((paper, version))
    if old == note:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    row = dict(id=paper, version=version, note=note)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("get", "save"))
    parser.add_argument("paper", help="stable identifier without the version")
    parser.add_argument("version", help="exact paper version")
    parser.add_argument("--revision", help="compare a repository@revision on get")
    args = parser.parse_args()
    paper, version = args.paper.strip(), args.version.strip()
    if not paper or not version or (args.action == "save" and args.revision is not None):
        parser.error("supply a paper and version; --revision is for get only")
    path = index_path()
    try:
        if args.action == "save":
            save(path, paper, version, json.load(sys.stdin))
        else:
            result = lookup(records(path), paper, version, args.revision)
            print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
