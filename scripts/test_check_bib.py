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
NORMAL = ENTRY.replace("{example,", "{author2025nested,")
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
        self.assertTrue(paper_data.local(self.path).endswith(URL + "\n% Original key: example\n" + NORMAL + "\n"))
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
        before = self.path.read_bytes()
        self.assertEqual(bib.add(self.path, DOI), "author2025nested")
        self.assertEqual(self.path.read_bytes(), before)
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
        with self.assertRaisesRegex(ValueError, "author2025nested"):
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
        self.assertEqual(bib.add(self.path, DOI), "author2025nested")
        self.assertIn("@article(example, title={Old})", self.path.read_text())

    def test_official_key_collision(self):
        bib.add(self.path, DOI)
        second = ENTRY.replace("Nested", "Another")
        self.fetch.return_value = second
        bib.add(self.path, "10.1234/second")
        raw = paper_data.local(self.path)
        self.assertIn(NORMAL, raw)
        self.assertIn("% Original key: example\n" + second.replace("{example,", "{author2025another,"), raw)
        self.assertEqual(bib.add(self.path, "10.1234/second"), "author2025another")
        paper_data.check(paper_data.local)

    def test_same_openreview_id_and_case_insensitive_keys(self):
        url = "https://openreview.net/forum?id=EX"
        self.fetch.return_value = json.dumps({"notes": [{"content": {"_bibtex": ENTRY}}]})
        bib.add(self.path, url)
        self.assertEqual(bib.add(self.path, url + "#discussion"), "author2025nested")
        self.fetch.return_value = ENTRY.replace("example", "Example").replace("Title", "Different")
        bib.add(self.path, DOI)
        self.assertIn("@article{author2025nesteda,", paper_data.local(self.path))

    def test_doi_url_encoding_and_case(self):
        bib.add(self.path, "https://doi.org/10.1234/Test%28x%29")
        self.fetch.assert_called_once_with("https://doi.org/10.1234/Test(x)", "application/x-bibtex")
        self.assertEqual(bib.add(self.path, "10.1234/test(x)"), "author2025nested")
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

    def test_scholar_keys_and_suffixes(self):
        for n, suffix in enumerate(("", "a", "b")):
            self.fetch.return_value = (
                '@inproceedings{source, title={Streamlined knowledge distillation ' + str(n) + '},'
                ' author={Jeong, Hyeon-Jin and Lee, Han-Jin and Choi, Seok-Hwan}, year={2026}}')
            before = self.path.read_bytes() if n else b""
            self.assertEqual(bib.add(self.path, f"10.1234/{n}"), "jeong2026streamlined" + suffix)
            self.assertTrue(self.path.read_bytes().startswith(before))
        self.assertEqual(bib.available("x", set(["x"] + ["x" + chr(i) for i in range(97, 123)])), "xaa")
        self.assertFalse(bib.clean(self.path, apply=True))

    def test_literals_and_accents(self):
        self.path.write_text(r'''
@string{conf = "ML"}
@comment{ignore @article{not,a}}
@article(Old, title="An {Image} is Worth", author={Alexey Dosovitskiy}, year=2021)
@article{B, title={{The {BERT}: test}}, author={M{\"u}ller, A.}, year={2020}}
@misc{k, author="René Pérez", year=2024, title={A } # "Title", note={year=2000}}
@misc{unknown, title=conf, author="First Last", year=2000}
''')
        self.assertEqual(bib.clean(self.path), {
            "Old": "dosovitskiy2021image", "B": "muller2020bert", "k": "perez2024title"})
        self.assertFalse(self.manifest.exists())

    def test_legacy_duplicate_doi_and_arxiv(self):
        self.path.write_text('@misc{legacy, doi="https://doi.org/10.1234/TEST"}\n'
                             '@article{early, eprint={2401.00001v2}}')
        self.assertEqual(bib.add(self.path, DOI), "legacy")
        self.fetch.side_effect = [ARXIV, ENTRY]
        self.assertEqual(bib.add(self.path, "2401.00001"), "early")
        self.assertFalse(self.manifest.exists())

    def test_legacy_case_insensitive_collision(self):
        self.path.write_text("@misc{AUTHOR2025NESTED, title={Other}}")
        self.assertEqual(bib.add(self.path, DOI), "author2025nesteda")
        self.assertFalse(bib.clean(self.path))

    def test_clean_preview_apply_and_idempotence(self):
        old = ENTRY + "\n" + NORMAL.replace("Title", "Second")
        self.path.write_text(old)
        Path("sub").mkdir()
        main = Path("main.tex")
        sub = Path("sub/part.tex")
        backup = Path("main.orig.tex")
        main.write_bytes(b"\\citep*[see][p. 1]{example, author2025nested} % \\cite{example}\r\n"
                         b"\\label{example} \\verb|\\cite{example}| \\nocite{*}\r\n")
        sub.write_text(r"\citet{example} and \cite{other, % example" + "\n example}"
                       r"\begin{verbatim}\cite{example}\end{verbatim}")
        backup.write_bytes(main.read_bytes())
        self.assertEqual(bib.clean(self.path), {"example": "author2025nesteda"})
        self.assertFalse(self.manifest.exists())
        self.assertEqual(main.read_bytes(), backup.read_bytes())
        self.assertEqual(self.path.read_text(), old)
        bib.clean(self.path, apply=True)
        self.assertEqual(main.read_bytes(), backup.read_bytes().replace(b"{example,", b"{author2025nesteda,"))
        self.assertEqual(sub.read_text(), r"\citet{author2025nesteda} and \cite{other, % example"
                         + "\n author2025nesteda}" + r"\begin{verbatim}\cite{example}\end{verbatim}")
        self.assertEqual(self.path.read_text(), old.replace("{example,", "{author2025nesteda,"))
        paper_data.check(paper_data.local)
        self.assertFalse(bib.clean(self.path, apply=True))

    def test_clean_registered_claim_and_refuse_tamper(self):
        old = bib.MARK + URL + "\n" + ENTRY + "\n"
        self.path.write_text(old)
        claim = {"file": "main.tex", "quote": r"Result \cite{example}", "evidence": ["note.txt"]}
        Path("main.tex").write_text(claim["quote"])
        Path("note.txt").write_text("support")
        self.manifest.write_text(json.dumps({"$bib": {"refs.bib": bib.inspect(old)}, "$claims": {"id": claim}}))
        self.path.write_text(old.replace("2025", "2026"))
        with self.assertRaisesRegex(ValueError, "BibTeX changed"):
            bib.clean(self.path, apply=True)
        self.path.write_text(old)
        bib.clean(self.path, apply=True)
        self.assertEqual(self.path.read_text(), old.replace(ENTRY, NORMAL))
        self.assertEqual(paper_data.check(paper_data.local)[0]["quote"], r"Result \cite{author2025nested}")
        self.assertEqual(bib.add(self.path, DOI), "author2025nested")

    def test_clean_ambiguous_and_crossref(self):
        for text in (ENTRY + "\n" + ENTRY, ENTRY + "\n@misc{child, crossref={example}}"):
            self.path.write_text(text)
            with self.assertRaises(ValueError):
                bib.clean(self.path, apply=True)
            self.assertEqual(self.path.read_text(), text)
            self.assertFalse(self.manifest.exists())

    def test_clean_scope_and_swapped_keys(self):
        Path("paper").mkdir()
        self.path.write_text(ENTRY.replace("example", "author2025other") + "\n" +
                             NORMAL.replace("Nested", "Other"))
        text = r"\cite{author2025other,author2025nested}"
        Path("main.tex").write_text(text)
        inside = Path("paper/main.tex")
        inside.write_text(text)
        bib.clean(self.path, "paper", apply=True)
        self.assertEqual(inside.read_text(), r"\cite{author2025nested,author2025other}")
        self.assertEqual(Path("main.tex").read_text(), text)
        self.assertFalse(bib.clean(self.path, "paper"))

    def test_clean_rolls_back_on_write_failure(self):
        self.path.write_text(ENTRY)
        main = Path("main.tex")
        main.write_text(r"\cite{example}")
        write = Path.write_bytes

        def fail_manifest(path, data):
            if path == self.manifest:
                raise OSError("cannot write manifest")
            return write(path, data)

        with patch.object(Path, "write_bytes", fail_manifest), self.assertRaises(OSError):
            bib.clean(self.path, apply=True)
        self.assertEqual(self.path.read_text(), ENTRY)
        self.assertEqual(main.read_text(), r"\cite{example}")
        self.assertFalse(self.manifest.exists())
