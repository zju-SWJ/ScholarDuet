"""Exercise the delivery boundaries without contacting a model."""
import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import blind_read as blind


class BlindReadTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tex = Path(temp.name) / "main.tex"
        home = patch.object(Path, "home", return_value=self.tex.parent)
        home.start()
        self.addCleanup(home.stop)

    def write(self, body):
        self.tex.write_text(r"""\begin{abstract}Hidden summary.\end{abstract}
\section{Intro}
""" + body + "\n" + r"\bibliography{refs} Never deliver.", encoding="utf-8")
        return blind.plan(self.tex)

    def test_comment_list_and_teaser_display_name(self):
        self.tex.write_text(r"""\newcommand{\Name}{\textup{Example}}
\begin{document}
\begin{figure}\caption{\Name{}}\label{m}\end{figure}
\section{Intro}
First.
% hidden
See \ref{m}.

\begin{itemize}
\item Text.
\end{itemize}""", encoding="utf-8")
        rows, _ = blind.plan(self.tex)
        self.assertEqual(len(rows), 2)
        self.assertIn("Example", rows[0][1])
        self.assertIn("Text.", rows[1][1])

    def test_one_paragraph_at_a_time(self):
        rows, _ = self.write("First\nline. % hidden note\n\nSecond.\\par Third.\n\\paragraph{Topic.} Fourth.")
        self.assertEqual([t.split()[-1] for _, t, _, _ in rows], ["line.", "Second.", "Third.", "Fourth."])
        self.assertNotIn("hidden", str(rows).lower())
        self.assertNotIn("Never", str(rows))

    def test_placement_and_first_citation(self):
        pic = self.tex.parent / "chart.pdf"
        pic.write_bytes(b"one")
        source = r"""\begin{figure*}
\includegraphics[width=3in]{chart.pdf}
\caption{Early image.}\label{f}\end{figure*}

Before.

See \cref{t,f}.

Again \ref{f}.
\begin{table}\caption{Late table.}\label{t} Cell 71.\end{table}"""
        rows, report = self.write(source)
        self.assertEqual([r[2] for r in rows], [[], ["t", "f"], []])
        self.assertEqual(rows[1][3], [pic])
        local = list(blind.packets(self.tex, {2}))
        self.assertEqual(local[0][2:], (["f"], [pic]))
        for phrase in ("Early image", "Cell 71"):
            self.assertEqual([phrase in r[1] for r in rows], [False, True, False])
        pic.write_bytes(b"two")
        self.assertNotEqual(report, blind.plan(self.tex)[1])
        with self.assertRaisesRegex(ValueError, "citation"):
            self.write(source.replace("t,f", "f"))

    def test_range_and_bibliography_style_do_not_hide_text(self):
        rows, _ = self.write(r"""First.
\bibliographystyle{plain}

See \crefrange{a}{c}.

Later \ref{c}.
\begin{figure}\label{a}\end{figure}
\begin{figure*}\label{b}\end{figure*}
\begin{figure}\label{c}\end{figure}""")
        self.assertEqual([r[2] for r in rows], [[], ["a", "b", "c"], []])

    def test_comments_after_tex_line_breaks(self):
        rows, _ = self.write(r"""See \ref{t} for 70\%. % private
\begin{table}\label{t}
Baseline & 70\% \\% private
Other & 30\% \\\% visible % private
\end{table}""")
        text = rows[0][1]
        self.assertNotIn("private", text)
        self.assertIn(r"Baseline & 70\% " + r"\\", text)
        self.assertIn(r"\\\% visible", text)

    def test_back_matter_stays_hidden(self):
        for end in (r"\begin{thebibliography}{99}", r"\begin{appendices}", r"\appendix"):
            rows, _ = self.write("Body.\n" + end + "\nHidden.")
            self.assertNotIn("Hidden", str(rows))

    def test_registered_rows_only(self):
        root = self.tex.parent
        (root / "duet-paper.json").write_text(
            '{"rows.tex":{"source":"scores.json","columns":{"acc":"max"}}}', encoding="utf-8")
        (root / "scores.json").write_text('[{"method":"Base","acc":71}]', encoding="utf-8")
        data = root / "rows.tex"
        data.write_text("Base & 71.00 " + r"\\" + "\n", encoding="utf-8")
        body = "One.\n\n" + r"See \ref{t}.\begin{table}\label{t}\input{rows.tex}\end{table}"
        rows, _ = self.write(body)
        self.assertNotIn("71.00", rows[0][1])
        self.assertIn("71.00", rows[1][1])
        data.write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Regenerate"):
            self.write(body)
        with self.assertRaisesRegex(ValueError, "Unregistered"):
            self.write(body.replace("rows.tex", "private.tex"))
        with self.assertRaisesRegex(ValueError, "Expand"):
            self.write(r"\input{rows.tex}")

    def test_external_image_rejected(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.write(r"See \ref{f}.\begin{figure}\label{f}\includegraphics{../fig.png}\end{figure}")

    def test_record_requires_all_turns_in_order(self):
        rows, report = self.write("One.\n\nTwo.")
        self.assertTrue(blind.check(self.tex))
        report.parent.mkdir(parents=True)
        def log(seq):
            report.write_text("".join(json.dumps(dict(index=i, line=rows[i-1][0], labels=[],
                model=blind.MODEL, session=s, note="read")) + "\n" for i, s in seq), encoding="utf-8")
            return blind.records(report,rows)
        log([(1, "s")])
        with self.assertRaises(ValueError):
            blind.run(self.tex)
        for seq in [[(2, "s"), (1, "s")], [(1, "s"), (2, "other")]]:
            with self.assertRaises(ValueError):
                log(seq)
        log([(1, "s"), (2, "s")])
        blind.run(self.tex)
        self.assertFalse(blind.check(self.tex))
        self.write("One.\n\nChanged.")
        self.assertTrue(blind.check(self.tex))

    def test_local_change_and_reflow(self):
        body = "One.\n\nTwo words.\n\nThree.\n\nFour."
        rows, _ = self.write(body)
        keys = set(blind.keys(rows))
        def changed(text):
            after, _ = self.write(text)
            return [i for i, k in enumerate(blind.keys(after), 1) if k not in keys]
        self.assertEqual(changed(body.replace("Two words", "Two\n  words")), [])
        self.assertEqual(changed(body.replace("Two words", "Updated")), [2, 3])
        self.assertEqual(changed(body.replace("Two words.\n\n", "")), [2])
        self.assertEqual(changed(body.replace("Four.", "Last.")), [4])

    def test_teaser_before_intro_and_float_inside_paragraph(self):
        pic = self.tex.parent / "teaser.pdf"
        pic.write_bytes(b"image")
        fig = "\\begin{figure}\n\\includegraphics{teaser.pdf}\n\\caption{Overview.}\\label{f}\n\\end{figure}"
        intro = "\\section{Intro}\nFirst sentence.\n"
        rest = "Second sentence.\n\nSee \\ref{f}."
        self.tex.write_text("\\end{abstract}\n" + fig + "\n" + intro + rest, encoding="utf-8")
        early, report = blind.plan(self.tex)
        self.assertEqual([r[3] for r in early], [[], [pic]])
        self.tex.write_text(intro + fig + "\n" + rest, encoding="utf-8")
        inline, _ = blind.plan(self.tex)
        self.assertEqual(list(blind.keys(early)), list(blind.keys(inline)))
        self.assertEqual(inline[1][0], 9)
        self.tex.write_text(intro + fig.replace("\n", " ") + "\n" + rest, encoding="utf-8")
        single, _ = blind.plan(self.tex)
        self.assertEqual(len(single), 2)
        self.assertIn("Second sentence.", single[0][1])
        pic.write_bytes(b"changed")
        self.tex.write_text("\\end{abstract}\n" + fig + "\n" + intro + rest, encoding="utf-8")
        self.assertNotEqual(report, blind.plan(self.tex)[1])

    def test_float_moves_without_releasing_more_text(self):
        fig = r"\begin{table}[t]\caption{Result.}\label{t} 71.\end{table}"
        text = "First.\n\nSecond.\\ref{t}\n\nThird.\n\nFourth."
        a, _ = self.write(fig + "\n\n" + text)
        b, _ = self.write(text + "\n\n" + fig.replace("[t]", "[b]"))
        self.assertEqual(list(blind.keys(a)), list(blind.keys(b)))
        c, _ = self.write(text + "\n\n" + fig.replace("71", "72"))
        self.assertEqual([i for i,(x,y) in enumerate(zip(blind.keys(b), blind.keys(c)),1) if x != y], [2,3])

    def test_missing_image_or_response_stops_delivery(self):
        for images, response in [(["fig.png"], "ok"), ([], "")]:
            event = {"event": "result", "result": {"conversation_id": "s", "response": response, "status": "SUCCESS"}}
            proc = SimpleNamespace(stdin=io.StringIO(), stdout=[json.dumps(event)])
            with self.assertRaises(ValueError):
                blind.turn(proc, "s", "Only one paragraph", images)


if __name__ == "__main__":
    unittest.main()
