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
    def test_review_uses_exact_packet_and_rechecks_only_affected_claims(self, invoke):
        invoke.side_effect = lambda name, *args: dict(model=dual.MODELS[name], session="fresh-"+name,
                                                     report=dual.PASS)
        del self.spec["check"]
        self.claims["other"] = dict(file="draft.md", quote="Another finding.", evidence=["b.json"])
        self.manifest()
        with self.assertRaisesRegex(SystemExit, "review-claims"):
            paper.check(paper.local, verify=True)
        invoke.assert_not_called()
        paper.check(paper.local, review=True)
        self.assertEqual(invoke.call_count, 4)
        paper.check(paper.local, review=True)
        self.assertEqual(invoke.call_count, 4)
        self.write("a.json", "11")
        with self.assertRaisesRegex(SystemExit, "delta"):
            paper.check(paper.local)
        self.assertEqual(invoke.call_count, 4)
        invoke.side_effect = FileNotFoundError("offline")
        with self.assertRaises(SystemExit):
            paper.check(paper.local, review=True)
        self.assertEqual(invoke.call_count, 6)
        prompt = invoke.call_args.args[1]
        self.assertIn("11", prompt)
        self.assertIn("Summary. A improved.", prompt)
        self.assertNotIn("Another finding.", prompt)
        with self.assertRaises(SystemExit):
            paper.check(paper.local)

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
