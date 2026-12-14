"""Offline checks with temporary repositories and synthetic client responses."""
import io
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
        review.main([])
        review.main([])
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
    def test_brief_reuse_separate_from_git(self, invoke):
        with patch.object(Path, "home", return_value=Path.cwd()):
            brief = Path("proposal.md")
            brief.write_text("one", encoding="utf-8")
            review.main(["--brief", str(brief)])
            brief.write_text("one\n", encoding="utf-8")
            review.main(["--brief", str(brief)])
            self.assertEqual(invoke.call_count, 2)
            brief.write_text("two", encoding="utf-8")
            review.main(["--brief", str(brief)])
            self.assertEqual(invoke.call_count, 4)
            review.main([])
            review.main(["--fresh"])
            self.assertEqual(invoke.call_count, 8)
            review.staged(summary="changed premise")
            self.assertEqual(invoke.call_count, 10)

    @patch("dual_review.invoke")
    def test_only_recheck_reads_both_first_reports_and_decisions(self, invoke):
        with patch.object(Path, "home", return_value=Path.cwd()):
            Path("plan.md").write_text("proposal", encoding="utf-8")
            for args, target, folder in [([], "+before", ".git/dual-review"),
                                         (["--brief", "plan.md"], "proposal", ".cache/scholar-duet/briefs")]:
                invoke.side_effect = lambda name, *args: dict(response(name, "", 1),
                    report=f"{name} first objection\n{review.FAIL}")
                with self.assertRaises(SystemExit):
                    review.main(args)
                path = next(Path(folder).glob("*.json"))
                self.assertIn("全面审查", invoke.call_args.args[1])
                invoke.side_effect = response
                for flags in (["--fixes", str(path), "-"], ["--final"]):
                    invoke.reset_mock()
                    with patch("sys.stdin", io.StringIO("lead decision and test")):
                        review.main(args + flags)
                    self.assertEqual(invoke.call_count, 2)
                    for call in invoke.call_args_list:
                        prompt = call.args[1]
                        self.assertIn(target, prompt)
                        self.assertIn("修复复核" if "--fixes" in flags else "独立终审", prompt)
                        for note in ("codex first objection", "gemini first objection", "lead decision and test"):
                            self.assertEqual(note in prompt, "--fixes" in flags)
                review.main(args)
                self.assertEqual(invoke.call_count, 2)  # Reuse the final PASS.

    @patch("dual_review.invoke")
    def test_reject_missing_or_misplaced_fix_notes(self, invoke):
        for flags in (["--fixes", "r", "-"], ["--fixes", "r", "-", "--final"], ["--fixes", "r", "-", "--brief", "-"]):
            with patch("sys.stdin", io.StringIO("")), patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit):
                    review.main(flags)
        invoke.assert_not_called()

    @patch("dual_review.invoke")
    def test_lead_can_resolve_a_split_on_this_tree_only(self, invoke):
        invoke.side_effect = lambda name, *args: dict(response(name, "", 1),
            report=review.PASS if name == "codex" else review.FAIL)
        with self.assertRaises(SystemExit):
            review.main([])
        path = next(Path(".git/dual-review").glob("*.json"))
        reports = json.loads(path.read_text())["reports"]
        with self.assertRaises(SystemExit):
            review.main(["--accept", str(path), " "])
        with self.assertRaises(SystemExit):
            review.staged()
        review.main(["--accept", str(path), "The test verifies the denominator is positive."])
        review.staged()
        self.assertEqual(reports, json.loads(path.read_text())["reports"])
        self.assertEqual(invoke.call_count, 2)
        Path("file").write_text("changed", encoding="utf-8")
        review.git("add", "file")
        with self.assertRaises(SystemExit):
            review.main([])
        self.assertEqual(invoke.call_count, 4)

    def test_lead_cannot_replace_a_missing_report_or_two_failures(self):
        path = Path(".git/dual-review/test.json")
        rows = {n: dict(response(n, "", 1), report=review.FAIL) for n in review.MODELS}
        for pair in (rows, {"codex": response("codex", "", 1)}):
            review.store(path, dict(reports=pair))
            with self.assertRaises(SystemExit):
                review.main(["--accept", str(path), "checked"])
            self.assertFalse(review.approved(dict(reports=pair, reason="checked"), path))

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
    @patch("dual_review.records_for", side_effect=SystemExit("review failed"))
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

    def test_model_change_preserves_old_verdict_but_checks_live_calls(self):
        pair = {n: response(n, "", 1) for n in review.MODELS}
        with patch.dict(review.MODELS, codex="gpt-other"):
            self.assertTrue(review.passed(pair))
            self.assertFalse(review.valid_reports(pair, current=True))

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
        with self.assertRaises(SystemExit):
            review.check_record(review.base_tree(), self.tree)
        self.assertEqual(invoke.call_count, 2)

    @patch("dual_review.invoke")
    def test_hook_only_warns_without_a_record_and_blocks_unresolved_reviews(self, invoke):
        oid = review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                         "commit-tree", self.tree, "-m", "fixture")
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            review.check_push([oid], {oid})
            self.assertIn("无对应双审记录", output.getvalue())
        invoke.assert_not_called()
        invoke.side_effect = lambda name, *args: dict(response(name, "", 1),
            report=review.PASS if name == "gemini" else review.FAIL)
        with self.assertRaises(SystemExit):
            review.main([])
        with self.assertRaises(SystemExit):
            review.check_push([oid], {oid})
        path = next(Path(".git/dual-review").glob("*.json"))
        review.main(["--accept", str(path), "Verified the data"])
        review.check_push([oid], {oid})
        self.assertEqual(invoke.call_count, 2)

    @patch("dual_review.invoke")
    def test_interrupted_recheck_preserves_original_report(self, invoke):
        invoke.side_effect = lambda name, *args: dict(response(name, "", 1), report=review.FAIL)
        with self.assertRaises(SystemExit):
            review.main([])
        path = next(Path(".git/dual-review").glob("*.json"))
        first = path.read_bytes()
        invoke.side_effect = FileNotFoundError("offline")
        with patch("sys.stdin", io.StringIO("retest")), self.assertRaises(SystemExit):
            review.main(["--fixes", str(path), "-"])
        self.assertEqual(next(path.parent.glob("prior-*.json")).read_bytes(), first)
        with self.assertRaises(SystemExit):
            review.check_record(review.base_tree(), self.tree)

    @patch("dual_review.records_for")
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

    @patch("dual_review.invoke")
    def test_reviewed_fix_supersedes_failure_only_for_matching_files(self, invoke):
        def commit():
            parent = review.git("rev-parse", "--revs-only", "HEAD")
            oid = review.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                             "commit-tree", review.git("write-tree"), "-m", "fixture",
                             *(["-p", parent] if parent else []))
            review.git("update-ref", "HEAD", oid)
            return oid
        invoke.side_effect = lambda n, *args: dict(response(n, "", 1), report=review.FAIL)
        with self.assertRaises(SystemExit):
            review.staged()
        failed = commit()
        Path("notes").write_text("unrelated")
        review.git("add", "notes")
        invoke.side_effect = response
        review.staged()
        notes = commit()
        with self.assertRaisesRegex(SystemExit, "未通过"):
            review.check_push([failed, notes], {notes})
        Path("file").write_text("fixed")
        review.git("add", "file")
        review.staged()
        fixed = commit()
        review.check_push([failed, notes, fixed], {fixed})
        with self.assertRaisesRegex(SystemExit, "未通过"):
            review.check_push([failed, notes, fixed], {notes, fixed})
        self.assertEqual(invoke.call_count, 6)

    def test_select_registered_sources_and_renames(self):
        spec = {"$claims": {"gain": {"file": "draft.tex", "evidence": ["scores.json"]}}}
        Path(paper_data.MANIFEST).write_text(json.dumps(spec))
        review.git("add", paper_data.MANIFEST)
        before = review.git("write-tree")
        self.assertTrue(review.paper_changed(before, {"scores.json"}))
        self.assertFalse(review.paper_changed(before, {"notes.md"}))
        review.git("mv", "file", "new")
        self.assertEqual(review.changed_paths(before, review.git("write-tree")), {"file", "new"})

    @patch("dual_review.check_record")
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
