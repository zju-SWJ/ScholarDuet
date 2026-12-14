"""Offline tests for the personal paper rules. Real typesetting when available."""
from contextlib import redirect_stdout
from io import StringIO
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_prose_scope_and_lines(self):
        src = r"""\title{Why?}
\bibliographystyle{plain}
\begin{abstract}
What changes?
\end{abstract}
\section{Introduction}
Does the result generalize? We test it---twice---on held-out data.
% \section{Ignored?}
\begin{figure*}
\caption{One; two; three.}
\end{figure*}
\subsection*[Short]{Does \emph{order} matter?}
For details see \ref{extra} and \cref{extra}.
\appendix
\section{Further questions?}\label{extra}"""
        self.assertEqual(list(style.prose_notes(src)), [
            (4, "question in abstract"), (12, "question heading"), (13, "2 appendix references")])

    def test_prose_density(self):
        src = r"""\section{Results}
We cite \cite{1,2,3,4,5,6,7,8,9,10}. $a;b;c$ \; \;
\begin{multline}1,2,3,4,5,6,7,8,9,10\end{multline}
\item 1 2 3 4 5 6
\item 7 8 9 10 11 12

One; two; three---four---five—six.

1.5\% 2 3 4 5 6 7 8 9 10."""
        notes = dict(style.prose_notes(src + "\n\n" + "word " * 52))
        self.assertEqual(list(notes), [7, 9, 11])
        self.assertIn("semicolons", notes[7])
        self.assertIn("dashes", notes[7])
        self.assertIn("10 numbers", notes[9])
        self.assertIn("52 words", notes[11])

    def test_prose_cannot_fail_or_bypass_layout(self):
        with tempfile.TemporaryDirectory() as td, patch.object(style, "check_paragraphs") as check:
            tex = Path(td) / "draft.tex"
            tex.write_text(r"\section{Why?}", encoding="utf-8")
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(style.main([str(tex), "--prose-only"]), 0)
                check.assert_not_called()
                self.assertIn("[STYLE]", output.getvalue())
                check.return_value = ["too long"]
                self.assertEqual(style.main([str(tex), "--compare-pdf"]), 1)
                check.assert_called_once_with(tex, engine="pdflatex", compare_pdf=True)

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
