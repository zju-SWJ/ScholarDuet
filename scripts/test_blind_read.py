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

    def test_section_title_does_not_truncate_later_prose(self):
        intro = "First.\n\\section*{Impact Statement}\nContext.\n\\section{Conclusion}\n"
        old, _ = self.write(intro + "Gain: 3 points.")
        new, _ = self.write(intro + "Gain: 30 points.")
        self.assertIn("Gain: 30 points.", new[-1][1])
        self.assertNotEqual(list(blind.keys(old)), list(blind.keys(new)))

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

    def test_preview_accepts_project_tables_without_sending_or_registering_them(self):
        (self.tex.parent / "rows.tex").write_text("private rows", encoding="utf-8")
        self.tex.write_text(r"\section{A} See \ref{t}.\begin{table}\label{t}\input{rows.tex}\end{table}")
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            blind.run(self.tex, preview=True)
        self.assertIn("['t']", out.getvalue())
        self.assertNotIn("private rows", out.getvalue())
        with self.assertRaisesRegex(ValueError, "Missing duet-paper"):
            blind.plan(self.tex)
        self.tex.write_text(self.tex.read_text().replace(r"See \ref{t}.", "No citation."))
        with self.assertRaisesRegex(ValueError, "No body citation"):
            blind.run(self.tex, preview=True)

    def test_external_image_rejected(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.write(r"See \ref{f}.\begin{figure}\label{f}\includegraphics{../fig.png}\end{figure}")

    def test_record_requires_all_turns_in_order(self):
        rows, report = self.write("One.\n\nTwo.")
        self.assertTrue(blind.check(self.tex))
        report.parent.mkdir(parents=True)
        def log(seq):
            report.write_text("".join(json.dumps(dict(index=i, line=rows[i-1][0], labels=[],
                model=blind.MODEL, session=s, claims=[], note="read")) + "\n" for i, s in seq), encoding="utf-8")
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

    def test_distant_references_depend_on_evidence_without_duplicate_delivery(self):
        pic = self.tex.parent / "chart.png"
        pic.write_bytes(b"before")
        body = r"""See \cref{a,b}.

Transition.

Unrelated.

As in \ref{a}.

Transition.

As in \ref{b}.
\begin{table}\label{a} 71.\end{table}
\begin{figure}\label{b}\includegraphics{chart.png}\end{figure}"""
        rows, report = self.write(body)
        self.assertEqual([row[2] for row in rows], [["a","b"], [], [], [], [], []])
        index, ids, _, _ = blind.coverage(self.tex, rows, report)
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(json.dumps({key: dict(model="m", session="s", index=i+1, note="ok", claims=[],
            labels=rows[i][2]) for i, key in enumerate(ids)}), encoding="utf-8")
        def pending(text):
            return blind.coverage(self.tex, *self.write(text))[-1]
        self.assertEqual(pending(body), [])
        self.assertEqual(pending(body.replace("71", "72")), [0, 1, 3, 4])
        pic.write_bytes(b"after")
        self.assertEqual(pending(body), [0, 1, 5])

    def test_reader_claims_require_explicit_decision_and_local_quotes(self):
        text = r"Body. Second.\begin{table}Table only.\end{table}"
        self.assertEqual(blind.extract("ok\nNONE", text), ("ok", []))
        self.assertEqual(blind.extract("ok\nCLAIM Body.\nCLAIM Second.", text),
                         ("ok", ["Body.", "Second."]))
        for response in ("ok", "ok\nCLAIM Invented.", "ok\nCLAIM Table only.",
                         "ok\nNONE\nCLAIM Body.", "CLAIM Body.\nNONE"):
            with self.assertRaises(ValueError):
                blind.extract(response, text)

    def test_literature_only_registration_without_giving_reader_the_notes(self):
        self.write("Prior work requires labels.")
        source = dict(paper="Example v1", read="full", at="§3", finding="Private note",
                      code="not-applicable")
        spec = dict(file="main.tex", quote="Prior work requires labels.", literature=[source])
        manifest = self.tex.parent / "duet-paper.json"
        manifest.write_text(json.dumps({"$claims": {"prior": spec}}), encoding="utf-8")
        with patch.object(blind.subprocess, "Popen"), patch.object(blind, "turn",
                return_value=("s", "ok\nCLAIM Prior work requires labels.")) as turn:
            blind.run(self.tex)
            self.assertNotIn("Private note", turn.call_args.args[2])
        self.assertFalse(blind.check(self.tex))
        source["read"] = "abstract"
        manifest.write_text(json.dumps({"$claims": {"prior": spec}}), encoding="utf-8")
        self.assertIn("full text", blind.check(self.tex)[0])

    def hints(self):
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(blind.check(self.tex), [])
        return [s for s in out.getvalue().splitlines() if s.startswith("[NOTE]")]

    def test_blind_comparison_and_registry_only_changes(self):
        root = self.tex.parent
        manifest = root / "duet-paper.json"
        self.tex = root / "paper" / "main.tex"
        self.tex.parent.mkdir()
        self.write("Earlier.\n\nFirst result. Second\nresult.")
        def register(file, quote):
            spec = dict(file=file, quote=quote, evidence=["private.json"])
            manifest.write_text(json.dumps({"$claims": {"secret-id": spec}}), encoding="utf-8")
        register("other.tex", "First result. Second result.")
        with patch.object(blind.subprocess, "Popen"), patch.object(blind, "turn",
                side_effect=[("s", "ok\nNONE"), ("s", "ok\nCLAIM First result.\nCLAIM Second result.")]) as turn:
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                blind.run(self.tex)
            self.assertIn("unregistered", out.getvalue())
            self.assertEqual(turn.call_count, 2)
            for call in turn.call_args_list:
                for hidden in ("secret-id", "private.json", "other.tex"):
                    self.assertNotIn(hidden, call.args[2])
        with patch.object(blind, "read", side_effect=AssertionError("unexpected reread")):
            self.assertEqual(len(self.hints()), 2)
            register("paper/main.tex", "First result.")
            self.assertEqual(len(self.hints()), 1)
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                blind.run(self.tex)
            self.assertIn("unregistered", out.getvalue())
            register("paper/main.tex", "First result. Second result.")
            blind.run(self.tex)
            self.assertFalse(blind.check(self.tex))
            manifest.unlink()
            self.assertEqual(len(self.hints()), 2)

    def test_display_name_change_invalidates_evidence(self):
        for suffix in ('{}', '2'):
            with self.subTest(suffix=suffix):
                self.check_display_name_change(suffix)

    def check_display_name_change(self, suffix):
        macro = r"\newcommand{\Name}{\textup{Alpha}}"
        sentence = r"\Name" + suffix + " leads."
        self.tex.write_text(macro + "\n\n" + r"\section{Results}" + sentence, encoding="utf-8")
        before = blind.plan(self.tex)[1]
        spec = dict(file="main.tex", quote=sentence, evidence=["data.json"], check="test.py")
        files = {"data.json": "{}", "test.py": "def check(item): return True"}
        def read(path):
            return blind.paper_data.local(self.tex) if path == "main.tex" else files[path]
        blind.paper_claims.check({"lead": spec}, read, verify=True)
        self.tex.write_text(read("main.tex").replace("Alpha", "Beta"), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "verify-claims"):
            blind.paper_claims.check({"lead": spec}, read)
        self.assertNotEqual(before, blind.plan(self.tex)[1])

    def test_claim_inside_a_different_name_does_not_cover_its_own_sentence(self):
        self.write("LongName wins. Name wins.")
        spec = dict(file="main.tex", quote="LongName wins.", evidence=["data.json"])
        (self.tex.parent / "duet-paper.json").write_text(
            json.dumps({"$claims": {"result": spec}}), encoding="utf-8")
        with patch.object(blind.subprocess, "Popen"), patch.object(blind, "turn",
                return_value=("s", "ok\nCLAIM Name wins.")):
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                blind.run(self.tex)
            self.assertIn("unregistered", out.getvalue())

    def test_duplicate_becoming_unique_requires_a_fresh_read(self):
        body = "Intro.\n\nMetric.\n\nUp.\n\nMetric.\n\nUp."
        self.write(body)
        turns = [("s", "ok\nNONE")] * 4 + [("s", "ok\nCLAIM Up.")]
        with patch.object(blind.subprocess, "Popen"), patch.object(blind, "turn", side_effect=turns):
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                blind.run(self.tex)
            self.assertIn("unregistered", out.getvalue())
        rows, report = self.write(body.replace("Up.", "Down.", 1))
        self.assertIn(4, blind.coverage(self.tex, rows, report)[-1])

    def test_repeated_passage_cannot_overwrite_a_finding(self):
        self.write("Intro.\n\nMetric.\n\nScore rose.\n\nMetric.\n\nScore rose.")
        turns = [("s", "ok\nNONE")] * 5
        turns[2] = ("s", "ok\nCLAIM Score rose.")
        with patch.object(blind.subprocess, "Popen"), patch.object(blind, "turn", side_effect=turns):
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                blind.run(self.tex)
            self.assertIn("unregistered", out.getvalue())
        self.assertEqual(len(self.hints()), 1)

    def test_distinguish_macro_and_literal_and_strip_tex_comments(self):
        self.tex.write_text(r"""\newcommand{\Name}{\textup{Example}}
\section{Results}
\Name{} improved % internal
by 1\%.

Example improved by 1\%.""", encoding="utf-8")
        quote = r"Example improved by 1\%."
        spec = dict(file="main.tex", quote=quote, evidence=["scores.json"])
        manifest = self.tex.parent / "duet-paper.json"
        manifest.write_text(json.dumps({"$claims": {"literal": spec}}), encoding="utf-8")
        with patch.object(blind.subprocess, "Popen"), patch.object(blind, "turn",
                return_value=("s", "ok\nCLAIM " + quote)):
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                blind.run(self.tex)
            self.assertIn("unregistered", out.getvalue())
        self.assertEqual(len(self.hints()), 1)
        macro = dict(spec, quote=r"\Name{} improved by 1\%.")
        manifest.write_text(json.dumps({"$claims": {"literal": spec, "macro": macro}}), encoding="utf-8")
        self.assertFalse(blind.check(self.tex))
        item = blind.paper_claims.packet("macro", macro, lambda f: blind.paper_data.local(self.tex)
                                          if f == "main.tex" else "{}")
        self.assertNotIn("internal", item["paragraph"])

    def test_display_name_and_legacy_record(self):
        self.tex.write_text(r"""\newcommand{\Name}{\textup{Example}}
\section{Results}
\Name{} improved.""", encoding="utf-8")
        rows, report = blind.plan(self.tex)
        index, ids, _, _ = blind.coverage(self.tex, rows, report)
        index.parent.mkdir(parents=True, exist_ok=True)
        entry = dict(model="m", session="s", index=1, note="ok", labels=[])
        index.write_text(json.dumps({ids[0]: entry}), encoding="utf-8")
        self.assertIn("pending", blind.check(self.tex)[0])
        entry["claims"] = ["Example improved."]
        index.write_text(json.dumps({ids[0]: entry}), encoding="utf-8")
        self.assertIn("unregistered", self.hints()[0])
        spec = dict(file="main.tex", quote=r"\Name{} improved.", evidence=["scores.json"])
        (self.tex.parent / "duet-paper.json").write_text(
            json.dumps({"$claims": {"gain": spec}}), encoding="utf-8")
        self.assertFalse(blind.check(self.tex))

    def test_missing_image_or_response_stops_delivery(self):
        for images, response in [(["fig.png"], "ok"), ([], "")]:
            event = {"event": "result", "result": {"conversation_id": "s", "response": response, "status": "SUCCESS"}}
            proc = SimpleNamespace(stdin=io.StringIO(), stdout=[json.dumps(event)])
            with self.assertRaises(ValueError):
                blind.turn(proc, "s", "Only one paragraph", images)


if __name__ == "__main__":
    unittest.main()
