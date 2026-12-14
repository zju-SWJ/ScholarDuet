"""Run separate local CLI processes, with an isolated home and no model calls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import paper_claims


class ReadingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        self.project = self.home / "study"
        subprocess.run(["git", "init", "-q", str(self.project)], env=self.env, check=True)
        self.full = dict(read="full", at="§3, Appendix A", finding="Only on short runs.",
                         code=dict(revision="repo@v1", path="run.py#main"))

    def cli(self, note=None, *, cwd=None, version="v1", revision=None, fail=False):
        cmd = [sys.executable, str(Path(__file__).with_name("reading.py").resolve()),
               "save" if note is not None else "get", "paper", version]
        if revision:
            cmd.extend(["--revision", revision])
        out = subprocess.run(cmd, cwd=cwd or self.project, env=self.env, capture_output=True,
                             input=json.dumps(note), encoding="utf-8")
        self.assertEqual(out.returncode, 2 if fail else 0, out.stderr)
        return json.loads(out.stdout) if out.stdout else None

    def test_new_session_subfolder_isolation_and_code(self):
        self.assertEqual(self.cli()["status"], "unseen")
        self.cli(self.full)
        self.env["CODEX_THREAD_ID"] = "another-conversation"
        folder = self.project / "paper"
        folder.mkdir()
        found = self.cli(cwd=folder, revision="repo@v1")
        self.assertTrue(found["code_matches"])
        self.assertEqual(found["status"], "full-text-recorded")
        paper_claims.evidence_paths({"literature": [found["note"]]})
        self.assertFalse(self.cli(revision="repo@v2")["code_matches"])
        other = self.home / "other"
        other.mkdir()
        self.assertEqual(self.cli(cwd=other)["status"], "unseen")
        self.assertFalse((self.project / "duet-paper.json").exists())

    def test_partial_update_and_version_history(self):
        for read in ("abstract", "partial"):
            self.cli(dict(read=read, at="p. 1", finding="Initial notes."))
            self.assertEqual(self.cli()["status"], "incomplete")
        self.cli(dict(self.full, at="abstract"), fail=True)
        self.cli(self.full)
        self.cli(self.full)
        self.assertEqual(self.cli(version="v2"), dict(status="other-version", versions=["v1"]))
        self.cli(dict(self.full, finding="New study."), version="v2")
        self.assertEqual(self.cli()["note"]["finding"], self.full["finding"])
        self.cli(dict(self.full, finding="Updated note."))
        self.assertEqual(self.cli()["note"]["finding"], "Updated note.")
        self.assertEqual(self.cli(version="v2")["note"]["finding"], "New study.")
        journal, = self.home.rglob("*.jsonl")
        self.assertEqual(len(journal.read_text(encoding="utf-8").splitlines()), 5)

    def test_abstract_alone_is_not_a_body_location(self):
        for where in ("Abstract (p. 1)", "摘要（第1页）"):
            self.cli(dict(self.full, at=where), fail=True)
        self.cli(dict(self.full, at="Abstract, §3"))
        self.assertEqual(self.cli()["status"], "full-text-recorded")
