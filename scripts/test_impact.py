"""Exercise historical checks in an isolated project and Git snapshot."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import dual_review as dual
import paper_data as paper


class ImpactTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        demo = Path(__file__).resolve().parents[1] / "examples/impact"
        os.chdir(shutil.copytree(demo, Path(tmp.name) / "demo"))
        home = patch.object(Path, "home", return_value=Path(tmp.name) / "cache")
        home.start()
        self.addCleanup(home.stop)
        self.manifest = json.loads(paper.local(paper.MANIFEST))
        self.table = self.manifest["plot.csv"]
        self.save()

    def save(self):
        Path(paper.MANIFEST).write_text(json.dumps(self.manifest), encoding="utf-8")
        Path("plot.csv").write_text(paper.generate("plot.csv", self.table, paper.local), encoding="utf-8")

    def test_scope_and_reuse(self):
        with self.assertRaisesRegex(SystemExit, "--verify-impact"):
            paper.check(paper.local)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            paper.check(paper.local, scan=True)
        for result in ("full.json: clear", "partial.json: affected", "summary.json: unknown"):
            self.assertIn(result, output.getvalue())
        paper.check(paper.local)
        self.manifest["$claims"] = {"ranking": {"evidence": ["plot.csv", "runs/summary.json"]}}
        self.table["source"] = "runs/partial.json"
        self.save()
        with self.assertRaises(SystemExit) as error:
            paper.check(paper.local)
        self.assertRegex(str(error.exception), "partial.json: affected.*claim ranking, plot.csv")
        self.assertRegex(str(error.exception), "summary.json: unknown.*claim ranking")

    def test_git_reads_snapshot_without_executing_project_code(self):
        with patch.dict(os.environ, dual.clean_env(), clear=True):
            dual.git("init", "-q")
            dual.git("add", ".")
            original = dual.git("write-tree")
            paper.check(paper.local, scan=True)
            old = Path("runs/full.json")
            old.write_text(paper.local(old).replace("v1", "v2"), encoding="utf-8")
            dual.git("add", ".")
            with self.assertRaisesRegex(SystemExit, "--verify-impact"):
                dual.check_paper(dual.git("write-tree"))
            paper.check(paper.local, scan=True)
            Path("denominator.py").write_text("raise AssertionError('executed')", encoding="utf-8")
            dual.git("add", ".")
            with self.assertRaisesRegex(SystemExit, "--verify-impact"):
                dual.check_paper(dual.git("write-tree"))
            dual.check_paper(original)

    def test_invalid_or_failed_probe_cannot_clear_results(self):
        for body in ("return True", "return 'clear', ''", "raise SystemExit(0)"):
            Path("denominator.py").write_text("def check(path, text, evidence):\n    " + body, encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "full.json: unknown"):
                paper.check(paper.local, scan=True)
            with self.assertRaisesRegex(SystemExit, "full.json: unknown"):
                paper.check(paper.local)

    def test_fallback_cannot_hide_missing_evidence(self):
        Path("denominator.py").write_text("""def check(path, text, evidence):
    try:
        return "affected", evidence("override.txt")
    except (FileNotFoundError, ValueError):
        return "clear", "assumed defaults"
""", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "incomplete supporting evidence"):
            paper.check(paper.local, scan=True)
        Path("override.txt").write_text("changed setting", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "--verify-impact"):
            paper.check(paper.local)
        with self.assertRaisesRegex(SystemExit, "affected"):
            paper.check(paper.local, scan=True)
        script = Path("denominator.py")
        script.write_text(paper.local(script).replace("override.txt", "runs/../override.txt"), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "incomplete supporting evidence"):
            paper.check(paper.local, scan=True)

    def test_later_read_cannot_erase_a_failed_attempt(self):
        import impact
        read = unittest.mock.Mock(side_effect=["result", OSError(), "config"])

        def probe(path, text, evidence):
            try:
                evidence("shared.json")
            except OSError:
                pass
            return "clear", evidence("shared.json")

        result, _ = impact.verdict("test", "check.py", "", "run.json", read, probe)
        self.assertEqual(result, "unknown")

    def test_archived_input_must_match_actual_consumption(self):
        import hashlib
        src = '{"version":"v1"}'
        run = dict(input_path="input.json", input_sha256=hashlib.sha256(src.encode()).hexdigest(),
                   required_version="v2")
        Path("input.json").write_text('{"version":"v2"}', encoding="utf-8")
        Path("run.json").write_text(json.dumps(run), encoding="utf-8")
        self.manifest["$impact"] = {"version": dict(check="provenance.py", results=["run.json"])}
        self.manifest["$claims"] = {"usage": {"evidence": ["run.json"]}}
        self.save()
        with self.assertRaisesRegex(SystemExit, "run.json: unknown"):
            paper.check(paper.local, scan=True)
        Path("input.json").write_text(src, encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "run.json: affected"):
            paper.check(paper.local, scan=True)
        run["required_version"] = "v1"
        Path("run.json").write_text(json.dumps(run), encoding="utf-8")
        paper.check(paper.local, scan=True)
        Path("input.json").write_text('{"version":"v2"}', encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "supporting evidence changed"):
            paper.check(paper.local)

    def test_independent_copy_in_worktree_and_old_revision(self):
        import similar
        with patch.dict(os.environ, dual.clean_env(), clear=True):
            dual.git("init", "-q")
            expr = "total > 0 and accepted == 0"
            f = Path("other.py")
            f.write_text("def invalid(n, k):\n    return n > 0 and k == 0\n", encoding="utf-8")
            dual.git("add", "other.py")
            tree = dual.git("write-tree")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                similar.search(expr)
                f.write_text("def invalid(n, k):\n    return k == 0\n", encoding="utf-8")
                similar.search(expr)
                similar.search(expr, tree)
            self.assertEqual(output.getvalue().splitlines(), ["other.py:2"] * 2)
