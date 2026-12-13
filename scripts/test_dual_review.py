"""Offline checks with temporary repositories and synthetic client responses."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import dual_review as review
import paper_data


def response(client, prompt, timeout, cwd=None):
    return dict(model=review.MODELS[client], session=client + "-fresh", report="OK\n" + review.PASS)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        env = patch.dict(os.environ, review.clean_env(), clear=True)
        env.start()
        self.addCleanup(env.stop)
        review.git("init", "-q")
        Path("file").write_text("before", encoding="utf-8")
        review.git("add", "file")
        self.tree = review.git("write-tree")

    @patch("dual_review.invoke", side_effect=response)
    def test_cache_and_snapshot(self, invoke):
        review.staged()
        review.staged()
        self.assertEqual(invoke.call_count, 2)
        self.assertEqual({call.args[0] for call in invoke.call_args_list}, {"codex", "gemini"})
        self.assertEqual(len({call.args[1] for call in invoke.call_args_list}), 1)
        receipt = next(Path(".git/dual-review").glob("*.json"))
        data = json.loads(receipt.read_text(encoding="utf-8"))
        del data["reports"]["gemini"]
        receipt.write_text(json.dumps(data), encoding="utf-8")
        review.staged()
        self.assertEqual(invoke.call_count, 4)
        Path("file").write_text("after", encoding="utf-8")
        review.git("add", "file")
        review.staged()
        self.assertEqual(invoke.call_count, 6)
        review.check_snapshot(self.tree, [[sys.executable, "-c",
            "from pathlib import Path; assert Path('file').read_text(encoding='utf-8') == 'before'"]])
        with self.assertRaises(subprocess.CalledProcessError):
            review.check_snapshot(self.tree, [[sys.executable, "-c", "raise SystemExit(1)"]])

    @patch("dual_review.invoke", side_effect=response)
    def test_subdirectory_covers_whole_tree(self, invoke):
        review.git("config", "diff.relative", "true")
        Path("child").mkdir()
        os.chdir("child")
        review.staged()
        self.assertIn("+before", invoke.call_args.args[1])
        os.chdir("..")
        review.staged()
        self.assertEqual(invoke.call_count, 2)

    def test_large_diff_uses_only_staged_snapshot(self):
        Path("file").write_text("staged\n" * 55000, encoding="utf-8")
        review.git("add", "file")
        Path("file").write_text("private draft", encoding="utf-8")
        def inspect(client, prompt, timeout, cwd):
            folder = Path(cwd)
            self.assertEqual([p.name for p in folder.iterdir()], ["changes.diff"])
            diff = (folder / "changes.diff").read_text(encoding="utf-8")
            self.assertIn("+staged", diff)
            self.assertNotIn("private draft", diff)
            return response(client, prompt, timeout)
        with patch("dual_review.invoke", side_effect=inspect) as invoke:
            review.staged()
            self.assertEqual(len({call.args[3] for call in invoke.call_args_list}), 2)

    @patch("dual_review.check_snapshot")
    @patch("dual_review.review", side_effect=SystemExit("review failed"))
    def test_no_execution_before_approval(self, check, snapshot):
        oid = review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                         "commit-tree", self.tree, "-m", "fixture")
        with self.assertRaises(SystemExit):
            review.check_push([oid], {oid}, [["unused"]])
        snapshot.assert_not_called()

    def test_paper_output(self):
        spec = {"source": "res.json", "columns": {"acc": "max", "loss": "min", "cost": "none"}}
        rows = [{"method": "Ref", "reference": True, "acc": 99, "loss": 0, "cost": 1},
                {"method": "A_1", "acc": 80.001, "loss": 4, "cost": 2},
                {"method": "B", "acc": 80.002, "loss": 3, "cost": 3}]
        read = lambda path: json.dumps(rows)
        tex = paper_data.generate("rows.tex", spec, read)
        self.assertEqual(tex.count(r"\textbf{80.00}"), 2)
        self.assertEqual(tex.count(r"\textbf"), 3)
        self.assertIn(r"\textbf{3.00} & 3.00", tex)
        self.assertIn(r"A\_1", tex)
        self.assertIn("A_1,80.001,4,2", paper_data.generate("plot.csv", spec, read))
        rows[0]["acc"] = float("nan")
        with self.assertRaises(ValueError):
            paper_data.generate("rows.tex", spec, read)

    @patch("dual_review.invoke", side_effect=response)
    def test_paper_snapshot(self, invoke):
        spec = {"source": "res.json", "columns": {"score": "max"}}
        targets = {"rows.tex": spec, "plot.csv": spec}
        Path(paper_data.MANIFEST).write_text(json.dumps(targets), encoding="utf-8")
        Path("res.json").write_text('[{"method":"A","score":1},{"method":"B","score":2}]', encoding="utf-8")
        for name in targets:
            Path(name).write_text(paper_data.generate(name, spec, paper_data.local), encoding="utf-8")
        review.git("add", ".")
        correct = review.git("write-tree")
        for name, edit in [("rows.tex", lambda s: s.replace(r"\textbf{2.00}", "2.00")),
                           ("plot.csv", lambda s: s.replace("B,2", "B,3"))]:
            original = Path(name).read_text(encoding="utf-8")
            Path(name).write_text(edit(original), encoding="utf-8")
            review.git("add", name)
            Path(name).write_text(original, encoding="utf-8")
            bad = review.git("write-tree")
            oid = review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                             "commit-tree", bad, "-m", "fixture")
            with self.assertRaises(SystemExit):
                review.staged()
            with self.assertRaises(SystemExit):
                review.check_push([oid], {oid})
            review.git("add", name)
        invoke.assert_not_called()
        Path("res.json").write_text("[]", encoding="utf-8")
        review.check_paper(correct)

    def test_invalid_pair(self):
        for invalid in (dict(model="wrong"), dict(session="codex-fresh"), dict(session=""),
                        dict(report=review.FAIL), dict(report="")):
            rows = {client: response(client, "", 1) for client in review.MODELS}
            rows["gemini"].update(invalid)
            self.assertFalse(review.passed(rows))

    @patch("dual_review.invoke", side_effect=FileNotFoundError("missing CLI"))
    def test_unavailable(self, invoke):
        with self.assertRaises(SystemExit):
            review.staged()
        self.assertFalse(list(Path(".git/dual-review").glob("*.json")))

    @patch("dual_review.review")
    def test_merge_checks_both_real_parents(self, check):
        def commit(tree, *parents):
            return review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                              "commit-tree", tree, *parents, "-m", "fixture")
        empty = review.base_tree(None)
        left, right = commit(self.tree), commit(empty)
        merge = commit(self.tree, "-p", left, "-p", right)
        review.git("replace", merge, right)
        self.assertEqual(review.git("rev-parse", merge + "^{tree}", env=review.clean_env()), self.tree)
        review.check_push([merge], {merge})
        self.assertEqual([c.args for c in check.call_args_list], [(self.tree, self.tree), (empty, self.tree)])

    @patch("dual_review.review")
    def test_new_branch_ignores_stale_remote(self, check):
        oid = review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                         "commit-tree", self.tree, "-m", "fixture")
        review.git("update-ref", "refs/remotes/origin/stale", oid)
        review.git("init", "--bare", "-q", "empty.git")
        line = f"refs/heads/new {oid} refs/heads/new {'0' * len(oid)}"
        self.assertEqual(review.outgoing("empty.git", [line, line]), ([oid], {oid}))
        self.assertEqual(review.outgoing(".", [line.replace("0" * len(oid), oid)]), ([], {oid}))
        review.git("update-ref", "refs/heads/main", oid)
        self.assertEqual(review.outgoing(".", [line]), ([], {oid}))
        child = review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "commit-tree", review.base_tree(None), "-p", oid, "-m", "child")
        self.assertEqual(review.outgoing(".", [line.replace("0" * len(oid), child)]), ([], {oid}))
        check.assert_called_once_with(review.base_tree(None), self.tree)


if __name__ == "__main__":
    unittest.main()
