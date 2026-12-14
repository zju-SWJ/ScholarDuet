"""Synthetic official exports. No network or live project edits."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import check_bib as bib
import dual_review
import paper_data

DOI = "10.1234/test"
URL = "https://doi.org/" + DOI
ENTRY = '@article{example,\n  title = {{Nested} Title},\n  author = "A. Author", year = {2025}\n}'
ARXIV = '<meta name="citation_arxiv_id" content="2401.00001" />'


class BibTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        env = patch.dict(os.environ, dual_review.clean_env(), clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.path = Path("refs.bib")
        self.manifest = Path(paper_data.MANIFEST)
        mock = patch("check_bib.fetch", return_value=ENTRY)
        self.fetch = mock.start()
        self.addCleanup(mock.stop)

    def test_prefer_publication(self):
        self.fetch.side_effect = [ARXIV + '<a data-doi="10.48550/arXiv.2401.00001"><a data-doi="10.1234/test">', ENTRY]
        bib.add(self.path, "https://arxiv.org/abs/2401.00001v2")
        self.fetch.assert_called_with(URL, "application/x-bibtex")
        self.assertTrue(paper_data.local(self.path).endswith(URL + "\n" + ENTRY + "\n"))
        paper_data.check(paper_data.local)

    def test_preprint_only_without_publication(self):
        self.fetch.side_effect = [ARXIV, ENTRY]
        bib.add(self.path, "10.48550/arXiv.2401.00001")
        self.fetch.assert_called_with("https://arxiv.org/bibtex/2401.00001")
        self.fetch.side_effect = [ARXIV + "Journal&nbsp;reference:"]
        with self.assertRaisesRegex(ValueError, "publication DOI"):
            bib.export("2401.00001")

    def test_official_sources(self):
        self.fetch.side_effect = [
            '<code id="bibtex">' + ENTRY + '</code>',
            json.dumps({"notes": [{"content": {"_bibtex": {"value": ENTRY}}}]}),
            ENTRY, ENTRY,
        ]
        for url in ("https://proceedings.mlr.press/v1/a.html", "https://openreview.net/forum?id=EX",
                    "https://aclanthology.org/a.bib", "https://papers.nips.cc/t.bib"):
            self.assertEqual(bib.export(url), (url, ENTRY))

    def test_failed_import_does_not_create_files(self):
        self.fetch.side_effect = [ARXIV + '<a data-doi="10.1234/test">', OSError("offline")]
        with self.assertRaises(OSError):
            bib.add(self.path, "2401.00001")
        self.fetch.side_effect = ["<html>challenge</html>", ENTRY + "\n" + ENTRY]
        for src in (DOI, DOI, "https://example.org/a.bib"):
            with self.assertRaises(ValueError):
                bib.add(self.path, src)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.manifest.exists())

    def test_preserve_and_refuse_to_reseal(self):
        legacy = b"@misc{old, title={Old}}\r\n"
        self.path.write_bytes(legacy)
        self.manifest.write_text('{"$claims": {}}', encoding="utf-8")
        bib.add(self.path, DOI)
        self.assertTrue(self.path.read_bytes().startswith(legacy))
        self.assertIn("$claims", json.loads(paper_data.local(self.manifest)))
        with self.assertRaisesRegex(ValueError, "Already present"):
            bib.add(self.path, DOI)
        before = self.manifest.read_bytes()
        self.fetch.return_value = ENTRY.replace("example", "another")
        text = paper_data.local(self.path)
        for changed in (text.replace("A. Author", "B"), text.replace(URL, "other"),
                        text + "\n" + ENTRY, legacy.decode(), text.replace("2025", "2024")):
            self.path.write_text(changed, encoding="utf-8")
            with self.assertRaises(ValueError):
                paper_data.check(paper_data.local)
            with self.assertRaises(ValueError):
                bib.add(self.path, DOI)
            self.assertEqual(before, self.manifest.read_bytes())

    def test_git_uses_snapshot_offline(self):
        git = dual_review.git
        git("init", "-q")
        bib.add(self.path, DOI)
        self.fetch.return_value = ENTRY.replace("example", "another")
        bib.add(self.path, "10.1234/second")
        self.fetch.side_effect = AssertionError("network during check")
        git("add", ".")
        tree = git("write-tree")
        clean = self.path.read_bytes()
        self.path.write_bytes(clean.replace(b"Title", b"Changed"))
        dual_review.check_paper(tree)
        git("add", ".")
        self.path.write_bytes(clean)
        with self.assertRaisesRegex(ValueError, "example"):
            dual_review.check_paper(git("write-tree"))

    def test_first_import_requires_staged_registration(self):
        git = dual_review.git
        git("init", "-q")
        Path("paper").mkdir()
        Path("old.bib").write_text(ENTRY, encoding="utf-8")
        git("config", "grep.patternType", "fixed")
        git("add", "old.bib")
        dual_review.check_paper(git("write-tree"))
        bib.add("paper/refs.bib", DOI)
        git("add", "paper")
        missing = git("write-tree")
        complete = self.manifest.read_bytes()
        self.manifest.write_text("{}", encoding="utf-8")
        git("add", ".")
        partial = git("write-tree")
        self.manifest.write_bytes(complete)
        git("add", ".")
        os.chdir("paper")
        for tree in (missing, partial):
            with self.assertRaisesRegex(SystemExit, "Stage both"):
                dual_review.check_paper(tree)
        dual_review.check_paper(git("write-tree"))

    def test_existing_parenthesized_key(self):
        self.path.write_text("@article(example, title={Old})", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Already present"):
            bib.add(self.path, DOI)

    def test_official_key_collision(self):
        bib.add(self.path, DOI)
        second = ENTRY.replace("Nested", "Another")
        self.fetch.return_value = second
        bib.add(self.path, "10.1234/second")
        raw = paper_data.local(self.path)
        self.assertIn(ENTRY, raw)
        self.assertIn("% Original key: example\n" + second.replace("{example,", "{example_2,"), raw)
        with self.assertRaisesRegex(ValueError, "Already present"):
            bib.add(self.path, "10.1234/second")
        paper_data.check(paper_data.local)

    def test_same_openreview_id_and_case_insensitive_keys(self):
        url = "https://openreview.net/forum?id=EX"
        self.fetch.return_value = json.dumps({"notes": [{"content": {"_bibtex": ENTRY}}]})
        bib.add(self.path, url)
        with self.assertRaisesRegex(ValueError, "Already present"):
            bib.add(self.path, url + "#discussion")
        self.fetch.return_value = ENTRY.replace("example", "Example").replace("Title", "Different")
        bib.add(self.path, DOI)
        self.assertIn("@article{Example_2,", paper_data.local(self.path))

    def test_doi_url_encoding_and_case(self):
        bib.add(self.path, "https://doi.org/10.1234/Test%28x%29")
        self.fetch.assert_called_once_with("https://doi.org/10.1234/Test(x)", "application/x-bibtex")
        with self.assertRaisesRegex(ValueError, "Already present"):
            bib.add(self.path, "10.1234/test(x)")
        paper_data.check(paper_data.local)

    def test_duplicate_manifest_keys_cannot_discard_evidence(self):
        for text in ('{"$claims":{"gap":{}},"$claims":{}}', '{"$bib":{"a.bib":{},"a.bib":{}}}'):
            self.manifest.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                paper_data.check(paper_data.local)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                bib.add(self.path, DOI)
            self.assertEqual(paper_data.local(self.manifest), text)
            self.assertFalse(self.path.exists())
