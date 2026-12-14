"""Replay a known defect against archived results. Git only checks local receipts."""
import hashlib
import json
from pathlib import Path


def relative(name):
    path = Path(name)
    if not name or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"expected a project-relative path: {name!r}")
    return path


def consumers(targets, claims):
    uses = {}
    for target, spec in targets.items():
        uses.setdefault(relative(spec["source"]), set()).add(target)
    for name, spec in claims.items():
        for path in spec.get("evidence", []):
            path = relative(path)
            uses.setdefault(path, set()).add(f"claim {name}")
            for target, table in targets.items():
                if path == Path(target):
                    uses[relative(table["source"])].add(f"claim {name}")
    return uses


def candidates(roots, uses, scan):
    if not isinstance(roots, list) or not roots:
        raise ValueError("expected a nonempty results list")
    paths = set()
    for name in roots:
        root = relative(name)
        if scan:
            files = ({p for p in root.rglob("*") if p.suffix in (".json", ".jsonl") and p.is_file()}
                     if root.is_dir() else {root})
            if not files:
                raise ValueError(f"{root}: no JSON/JSONL results")
            paths.update(files)
        # The Git snapshot need not have the same files or directories as the worktree.
        paths.update(p for p in uses if p == root or
                     (root in p.parents and p.suffix in (".json", ".jsonl")))
    return sorted(paths)


def verdict(issue, script, code, path, read, probe):
    text = read(str(path))
    payload = json.dumps(["impact-v1", issue, script, code, str(path), text], ensure_ascii=False)
    key = hashlib.sha256(payload.encode()).hexdigest()
    receipt = Path.home() / ".cache/scholar-duet/impact" / (key + ".json")

    if probe is None:
        if not receipt.exists():
            return "unknown", "not checked or changed"
        status, reason, deps = json.loads(receipt.read_text(encoding="utf-8"))
        if any(hashlib.sha256(read(p).encode()).hexdigest() != digest for p, digest in deps.items()):
            return "unknown", "supporting evidence changed"
        return status, reason

    deps = {}
    failed = False

    def evidence(name):
        nonlocal failed
        try:
            name = str(relative(name))
            contents = read(name)
            deps[name] = hashlib.sha256(contents.encode()).hexdigest()
            return contents
        except Exception:
            # A probe can catch this error and continue with defaults.
            failed = True
            raise

    receipt.unlink(missing_ok=True)
    try:
        status, reason = probe(str(path), text, evidence)
        if failed:
            return "unknown", "incomplete supporting evidence"
        if status not in ("clear", "affected", "unknown") or not isinstance(reason, str) or not reason.strip():
            raise ValueError("expected clear/affected/unknown and a reason")
    except (Exception, SystemExit) as exc:
        return "unknown", f"{type(exc).__name__}: {exc}"
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps([status, reason, deps], ensure_ascii=False), encoding="utf-8")
    return status, reason


def check(issues, targets, claims, read, *, scan=False):
    if not isinstance(issues, dict) or not issues:
        raise SystemExit("[impact] expected a nonempty $impact mapping")
    uses = consumers(targets, claims)
    blocked = []
    for issue, spec in issues.items():
        if set(spec) != {"check", "results"}:
            raise SystemExit(f"[impact] {issue}: expected check and results")
        paths = candidates(spec["results"], uses, scan)
        if not paths:
            continue
        script = str(relative(spec["check"]))
        code = read(script)
        probe = None
        if scan:
            namespace = {"__name__": "impact_probe"}
            try:
                exec(compile(code, script, "exec"), namespace)
            except SystemExit as exc:
                raise ValueError(f"{script} exited before checking") from exc
            probe = namespace.get("check")
            if not callable(probe):
                raise ValueError(f"{script}: expected check(path, text, evidence)")
        for path in paths:
            try:
                status, reason = verdict(issue, script, code, path, read, probe)
            except (FileNotFoundError, UnicodeDecodeError) as exc:
                status, reason = "unknown", str(exc)
            refs = uses.get(path)
            line = f"[impact] {issue} {path}: {status} ({reason})"
            if refs and status != "clear":
                blocked.append(line + " -> " + ", ".join(sorted(refs)))
            elif scan:
                print(line)
    if blocked:
        raise SystemExit("\n".join(blocked) + "\n[impact] Resolve before reuse. Run paper_data.py --verify-impact")
