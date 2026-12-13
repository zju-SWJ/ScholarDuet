"""Offline tests for the personal paper rules. Real typesetting when available."""
import shutil
import tempfile
import unittest
from pathlib import Path

import paper_data
import paper_style as style


class PaperStyleTests(unittest.TestCase):
    def test_display_ties_and_direction(self):
        self.assertEqual(style.best_indices({0: "1.0", 1: "1.00", 2: "1.01"}, "min"), {0, 1})
        self.assertEqual(style.best_indices({0: 2, 1: 3}, "max"), {1})
        self.assertEqual(style.best_indices({0: 2, 1: 3}, "none"), set())
        errors, warnings = [], []
        group = [(0, dict(val=9, bold=True, tbd=False)), (1, dict(val=7, bold=False, tbd=False))]
        style.check_ranking(group, "min", "latency", errors, warnings)
        self.assertEqual(len(errors), 1)
        self.assertFalse(warnings)

    def test_method_identity_does_not_win(self):
        raw = '[{"method":"A","acc":2},{"method":"B","ours":true,"acc":1}]'
        rows = paper_data.generate("rows.tex", {"source":"data.json","columns":{"acc":"max"}}, lambda _: raw)
        self.assertIn(r"A & \textbf{2.00}", rows)
        self.assertIn(r"\textbf{B} & 1.00", rows)

    @unittest.skipUnless(shutil.which("pdflatex"), "pdfLaTeX unavailable")
    def test_paragraph_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            tex = Path(td) / "article.tex"
            def paragraph(n):
                return r"\noindent " + r"\break ".join(["Text."] * n) + r"\par" + "\n"

            def write(n):
                doc = (r"\documentclass[twocolumn]{article}\begin{document}\raggedright" + "\n"
                       + paragraph(5) + paragraph(6) + paragraph(12) + paragraph(n)
                       + r"\begin{itemize}\item " + paragraph(15) + r"\end{itemize}"
                       + r"\onecolumn " + paragraph(16) + r"\end{document}")
                tex.write_text(doc, encoding="utf-8")

            write(12)
            self.assertEqual(style.check_paragraphs(tex), [])
            write(13)
            issues = style.check_paragraphs(tex)
            self.assertEqual(len(issues), 1)
            self.assertIn("article.tex:5 has 13 lines", issues[0])
            source = tex.read_text(encoding="utf-8")
            for intro in (r"{\itshape Motivation.} ", r"{\bfseries Setup.} "):
                with self.subTest(intro=intro):
                    grouped = source.replace(paragraph(13), intro + paragraph(13).removeprefix(r"\noindent "))
                    tex.write_text(grouped, encoding="utf-8")
                    self.assertIn("article.tex:5 has 13 lines", style.check_paragraphs(tex)[0])
            nested = paragraph(13).replace("Text.", "Text.\n" + r"\footnote{A note.}", 1)
            tex.write_text(source.replace(paragraph(13), nested), encoding="utf-8")
            self.assertIn("article.tex:5 has 13 lines", style.check_paragraphs(tex)[0])
            self.assertEqual(list(tex.parent.iterdir()), [tex])


if __name__ == "__main__":
    unittest.main()
