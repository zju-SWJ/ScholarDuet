"""Offline checks for content-bound evidence, without external services."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dual_review as dual
import paper_data as paper


class ClaimsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        home = patch.object(Path, "home", return_value=Path.cwd() / "home")
        home.start()
        self.addCleanup(home.stop)
        self.spec = dict(file="draft.md", quote="A improved.", evidence=["a.json", "b.json"],
                         check="verify.py")
        self.claims = {"delta": self.spec}
        self.manifest()
        self.write("draft.md", "Summary. A improved.\n\nAnother finding.")
        self.write("a.json", "3")
        self.write("b.json", "2")
        self.write("verify.py", """import json
def check(item):
    a, b = (json.loads(item['evidence'][key]) for key in ('a.json', 'b.json'))
    return item['quote'] == 'A improved.' and a > b
""")

    def manifest(self):
        self.write(paper.MANIFEST, json.dumps({"$claims": self.claims}))

    def write(self, name, value):
        Path(name).write_text(value, encoding="utf-8")

    def literature(self):
        record = dict(paper="Example v2", read="full", at="Appendix B", finding="Only run B improved.",
                      code=dict(revision="repo@v2", path="eval.py#run"))
        self.spec.pop("check")
        self.spec.pop("evidence")
        self.spec["literature"] = [record]
        self.manifest()
        return record

    @patch("dual_review.invoke")
    def test_each_source_needs_full_text_location_and_code_status(self, invoke):
        source = self.literature()
        for invalid in (dict(read="abstract"), dict(at=" Abstract "), dict(at="摘要"), dict(at=" "),
                        dict(finding=""), dict(code=None), dict(code={"revision": "v1"})):
            with self.subTest(invalid=invalid):
                self.spec["literature"] = [source, dict(source, **invalid)]
                self.manifest()
                with self.assertRaisesRegex(SystemExit, "literature"):
                    paper.check(paper.local)
        self.spec.update(literature=[source], check="verify.py")
        self.manifest()
        with self.assertRaisesRegex(SystemExit, "without check"):
            paper.check(paper.local, verify=True)
        invoke.assert_not_called()

    @patch("dual_review.invoke")
    def test_literature_is_part_of_overall_review_only(self, invoke):
        self.literature()
        self.assertIn("eval.py#run", json.dumps(paper.check(paper.local)))
        invoke.assert_not_called()
        invoke.side_effect = lambda name, *args: dict(model=dual.MODELS[name], session="fresh-"+name,
                                                     report=dual.PASS)
        with patch.dict(os.environ, dual.clean_env(), clear=True):
            dual.git("init", "-q")
            dual.git("add", paper.MANIFEST, "draft.md")
            original = dual.git("write-tree")
            dual.check_paper(original)
            invoke.assert_not_called()
            self.write("draft.md", "private edit")
            dual.main(["--paper", "draft.md"])
            prompt = invoke.call_args.args[1]
            self.assertIn("eval.py#run", prompt)
            self.assertNotIn("private edit", prompt)
            dual.main(["--paper", "draft.md"])
            self.assertEqual(invoke.call_count, 2)
            self.write("TODO.md", "Unrelated project task")
            dual.git("add", "TODO.md")
            tree = dual.git("write-tree")
            with patch.dict(dual.MODELS, gemini="gemini-new"):
                dual.main(["--paper", "draft.md"])
                dual.check_record(dual.base_tree(), tree)
                self.assertEqual(invoke.call_count, 2)
            self.spec["literature"][0]["finding"] = "New evidence"
            self.manifest()
            dual.git("add", paper.MANIFEST)
            dual.main(["--paper", "draft.md"])
            self.assertIn("New evidence", invoke.call_args.args[1])
            self.assertEqual(invoke.call_count, 4)

    def test_code_and_all_inputs(self):
        with self.assertRaisesRegex(SystemExit, "verify-claims"):
            paper.check(paper.local)
        paper.check(paper.local, verify=True)
        self.write("draft.md", "Summary. A\nimproved.\n\nUnrelated edit.")
        paper.check(paper.local)
        self.write("draft.md", "Correction. A improved.")
        with self.assertRaisesRegex(SystemExit, "delta"):
            paper.check(paper.local)
        self.write("draft.md", "Summary. A improved.")
        self.write("b.json", "4")
        with self.assertRaisesRegex(SystemExit, "verify-claims"):
            paper.check(paper.local)
        with self.assertRaisesRegex(SystemExit, "did not confirm"):
            paper.check(paper.local, verify=True)
        self.write("b.json", "2")
        self.write("verify.py", "def check(item): pass")
        for verify in [False, True]:
            with self.assertRaises(SystemExit):
                paper.check(paper.local, verify=verify)

    def test_self_contained_quote_ignores_surrounding_prose_only(self):
        self.spec["scope"] = "quote"
        self.manifest()
        paper.check(paper.local, verify=True)
        self.write("draft.md", "New lead-in. A improved. More context.")
        paper.check(paper.local)
        for change in ("A declined.", "B improved.", "BA improved."):
            self.write("draft.md", change)
            with self.assertRaises(SystemExit):
                paper.check(paper.local, verify=True)
        self.write("draft.md", "A improved.")
        self.write("b.json", "4")
        with self.assertRaisesRegex(SystemExit, "verify-claims"):
            paper.check(paper.local)
        with self.assertRaisesRegex(SystemExit, "did not confirm"):
            paper.check(paper.local, verify=True)

    def test_receipt_preserves_evidence_order(self):
        self.write("verify.py", "def check(item):\n    a, b = item['evidence'].values()\n    return int(a) > int(b)")
        paper.check(paper.local, verify=True)
        self.spec["evidence"].reverse()
        self.manifest()
        with self.assertRaisesRegex(SystemExit, "verify-claims"):
            paper.check(paper.local)
        with self.assertRaisesRegex(SystemExit, "did not confirm"):
            paper.check(paper.local, verify=True)

    def test_crlf_is_a_paragraph_break(self):
        Path("draft.md").write_bytes(b"A\r\n\r\nimproved.")
        with self.assertRaisesRegex(SystemExit, "unique"):
            paper.check(paper.local, verify=True)

    def test_early_exit_is_not_confirmation(self):
        for script in ("raise SystemExit(0)", "def check(item): raise SystemExit()"):
            self.write("verify.py", script)
            with self.assertRaisesRegex(SystemExit, "exited"):
                paper.check(paper.local, verify=True)
            with self.assertRaisesRegex(SystemExit, "verify-claims"):
                paper.check(paper.local)

    def test_unbound_claims(self):
        for text in ("Missing.", "A improved.\n\nA improved."):
            self.write("draft.md", text)
            with self.assertRaisesRegex(SystemExit, "unique"):
                paper.check(paper.local, verify=True)
        self.spec["quote"] = "x y x"
        self.manifest()
        self.write("draft.md", "x y x y x")
        with self.assertRaisesRegex(SystemExit, "unique"):
            paper.check(paper.local, verify=True)
        self.spec["evidence"] = []
        self.manifest()
        with self.assertRaisesRegex(SystemExit, "evidence"):
            paper.check(paper.local)

    @patch("dual_review.invoke")
    def test_one_review_includes_shared_evidence_and_full_manuscript(self, invoke):
        del self.spec["check"]
        self.claims["other"] = dict(file="draft.md", quote="Another finding.", evidence=["b.json"])
        self.write("draft.md", "A improved.\n\nAnother finding.\n\nAppendix context.")
        self.write("b.json", "SHARED-EVIDENCE")
        self.manifest()
        paper.check(paper.local, verify=True)
        invoke.assert_not_called()
        with patch.dict(os.environ, dual.clean_env(), clear=True):
            dual.git("init", "-q")
            dual.git("add", paper.MANIFEST, "draft.md", "a.json", "b.json")
            oid = dual.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "commit-tree", dual.git("write-tree"), "-m", "fixture")
            dual.git("update-ref", "HEAD", oid)
            invoke.side_effect = lambda name, *args: dict(model=dual.MODELS[name], session="fresh-"+name,
                                                         report=dual.FAIL)
            with self.assertRaises(SystemExit):
                dual.main(["--paper", "draft.md"])
            prompt = invoke.call_args.args[1]
            for value in ["Appendix context.", "delta", "other"]:
                self.assertIn(value, prompt)
            self.assertEqual(prompt.count("SHARED-EVIDENCE"), 1)
            with self.assertRaises(SystemExit):
                dual.check_push([oid], {oid})
            self.write("TODO.md", "New task")
            dual.git("add", "TODO.md")
            with self.assertRaisesRegex(SystemExit, "处理分歧"):
                dual.main(["--paper", "draft.md"])
            with self.assertRaisesRegex(SystemExit, "未通过"):
                dual.check_record(dual.base_tree(), dual.git("write-tree"))
            self.assertEqual(invoke.call_count, 2)

    @patch("dual_review.invoke")
    def test_interpretation_still_requires_the_registered_source(self, invoke):
        del self.spec["check"]
        self.manifest()
        Path("a.json").unlink()
        with self.assertRaisesRegex(SystemExit, "a.json"):
            paper.check(paper.local)
        invoke.assert_not_called()

    @patch("dual_review.invoke")
    def test_git_checks_exact_snapshot_without_running_code(self, invoke):
        with patch.dict(os.environ, dual.clean_env(), clear=True):
            dual.git("init", "-q")
            paper.check(paper.local, verify=True)
            dual.git("add", paper.MANIFEST, "draft.md", "a.json", "b.json", "verify.py")
            good = dual.git("write-tree")
            self.write("a.json", "1")
            dual.git("add", "a.json")
            oid = dual.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "commit-tree", dual.git("write-tree"), "-m", "test")
            self.write("a.json", "3")
            with patch("paper_claims.runpy.run_path") as checker:
                paper.check(paper.local)
                dual.check_paper(good)
                with self.assertRaisesRegex(SystemExit, "delta"):
                    dual.staged()
                with self.assertRaisesRegex(SystemExit, "delta"):
                    dual.check_push([oid], {oid})
                checker.assert_not_called()
            invoke.assert_not_called()
