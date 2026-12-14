"""Personal paper conventions shared by generators and final manuscript checks."""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

# Edit the author's defaults here. Papers supply their own comparison groups.
SHORT_PARAGRAPH = 6
MAX_PARAGRAPH = 12
BOLD_OWN_METHOD = True


def best_indices(displayed, direction):
    """Indices tied for best among the supplied, already formatted values."""
    if direction == "none":
        return set()
    choose = {"min": min, "max": max}[direction]
    values = {i: Decimal(str(v)) for i, v in displayed.items()}
    if len(values) < 2:
        return set()
    best = choose(values.values())
    return {i for i, v in values.items() if v == best}


def check_ranking(entries, direction, location, errors, warnings):
    """A project defines comparability. A group may span a row or a column."""
    values = {i: cell["val"] for i, cell in entries if cell["val"] is not None}
    if len(values) < 2:
        return
    expected = best_indices(values, direction)
    actual = {i for i, cell in entries if i in values and cell["bold"]}
    if actual != expected:
        pending = any(cell["tbd"] for _, cell in entries)
        messages = warnings if pending and not actual else errors
        messages.append(f"[{location}] bold mismatch ({direction}): "
                        f"expected {sorted(expected)}, got {sorted(actual)}")


def measure(tex, *, engine="pdflatex", compare_pdf=False):
    """Run a single pass on trusted local sources, reusing their aux and bbl."""
    tex = Path(tex).resolve()
    with tempfile.TemporaryDirectory(prefix="duet-lines-") as td:
        out = Path(td)
        shutil.copyfile(Path(__file__).with_name("paragraphs.tex"), out / "duet-tap.tex")
        command = [engine, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error",
                   f"-output-directory={out}", f"-jobname={tex.stem}",
                   r"\input{duet-tap.tex}\input{" + tex.name + "}"]
        build = subprocess.run(command, cwd=tex.parent, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=120)
        if build.returncode:
            raise ValueError(build.stdout.decode("utf-8", "replace")[-700:])
        if compare_pdf:
            def layout(file):
                return subprocess.check_output(["pdftotext", "-layout", str(file), "-"])
            pdf = tex.with_suffix(".pdf")
            if layout(out / pdf.name) != layout(pdf):
                raise ValueError("Measured layout text differs from the current build. Recompile first.")
        return (out / (tex.stem + ".duet")).read_text(encoding="utf-8").splitlines()


def check_paragraphs(tex, *, engine="pdflatex", compare_pdf=False):
    errors, short, uncertain = [], [], []
    measured = 0
    try:
        for record in measure(tex, engine=engine, compare_pdf=compare_pdf):
            end_group, start_group, env, file, start, _, previous, count = record.split("|")
            if env != "document":
                continue
            where = f"{file or Path(tex).name}:{start}"
            if int(previous) or not int(count):
                uncertain.append(where)
                continue
            lines = int(count)
            # Short, fully grouped text includes section headings. A local font
            # group at either end must never hide a long paragraph.
            if lines < SHORT_PARAGRAPH and int(start_group) and int(end_group):
                continue
            measured += 1
            if lines > MAX_PARAGRAPH:
                errors.append(f"[PARAGRAPH] {where} has {lines} lines (max {MAX_PARAGRAPH})")
            elif lines < SHORT_PARAGRAPH:
                short.append(f"{where} ({lines})")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return [f"[PARAGRAPH] Measurement failed: {exc}"]
    if not measured:
        return ["[PARAGRAPH] No ordinary two-column paragraphs measured. Check the template."]
    print(f"[PARAGRAPH] {measured} measured, {len(errors)} too long")
    if short:
        print(f"[NOTE] Under {SHORT_PARAGRAPH} lines: " + ", ".join(short))
    if uncertain:
        print("[NOTE] Inspect separately (display math or uncertain count): " + ", ".join(uncertain))
    return errors


def prose_notes(raw):
    """Locate English prose worth rereading, without scoring it or expanding TeX."""
    from paper_claims import body_start, tex_text

    src = tex_text(raw)
    main, appendix = (re.split(r"\\appendix\b", src, maxsplit=1) + [""])[:2]
    main = re.split(r"\\(?:bibliography\b|printbibliography\b|end\{document\})", main)[0]
    labels = set(re.findall(r"\\label\{([^{}]+)\}", appendix))
    abstract = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", main, re.S)
    first = body_start(main)
    spans = [abstract.span(1)] if abstract else []
    if first:
        spans.append((first.start(), len(main)))

    heading = (r"\\(?:(?:sub){0,2}section|paragraph)\*?\s*(?:\[[^\]]*\])?\s*"
               r"\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")
    skip = re.compile(r"\\begin\{((?:figure|table|align|equation|gather|multline|verbatim|algorithm)\*?)\}.*?\\end\{\1\}"
                      r"|\\\[.*?\\\]|\\\(.*?\\\)|\$\$.*?\$\$|(?<!\\)\$.*?(?<!\\)\$", re.S)
    boundaries = re.compile(heading + r"|\n[ \t]*\n|\\(?:par|item)\b|\Z")
    for start, end in spans:
        text = skip.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), main[start:end])
        line = main.count("\n", 0, start) + 1
        pos = 0
        for m in boundaries.finditer(text):
            if m[1] and "?" in m[1]:
                yield line + text.count("\n", 0, m.start()), "question heading"
            para = text[pos:m.start()].strip()
            offset = text.find(para, pos)
            pos = m.end()
            if not para:
                continue
            notes = paragraph_notes(para, labels, abstract and start == abstract.start(1))
            if notes:
                yield line + text.count("\n", 0, offset), ", ".join(notes)


def paragraph_notes(para, labels, in_abstract):
    notes = []
    refs = re.findall(r"\\(?:[cC]?ref|autoref)\*?\{([^{}]*)\}", para)
    jumps = sum(any(key.strip() in labels for key in ref.split(",")) for ref in refs)
    plain = re.sub(r"\\(?:label|\w*cite\w*|\w*ref|url)\*?(?:\[[^\]]*\])*\{[^{}]*\}|\\;", " ", para)
    plain = re.sub(r"\\[a-zA-Z]+|[{}~]", " ", plain)
    if in_abstract and "?" in plain:
        notes.append("question in abstract")
    sentences = re.split(r"(?<=[.?!])\s+", plain)
    longest = max(len(re.findall(r"\b[\w'-]+\b", s)) for s in sentences)
    numbers = len(re.findall(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?\b", plain))
    if longest >= 50:
        notes.append(f"~{longest} words in one sentence")
    if plain.count(";") >= 3 or any(s.count(";") >= 2 for s in sentences):
        notes.append("repeated semicolons")
    if len(re.findall(r"---|—", plain)) >= 3:
        notes.append("repeated dashes")
    if numbers >= 10:
        notes.append(f"~{numbers} numbers")
    if jumps >= 2:
        notes.append(f"{jumps} appendix references")
    return notes


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check LaTeX paragraphs and suggest passages to reread")
    parser.add_argument("tex", type=Path)
    parser.add_argument("--engine", choices=["pdflatex", "xelatex", "lualatex"], default="pdflatex")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare-pdf", action="store_true")
    mode.add_argument("--prose-only", action="store_true", help="Show prose notes without running LaTeX")
    args = parser.parse_args(argv)
    try:
        for line, note in prose_notes(args.tex.read_text(encoding="utf-8")):
            print(f"[STYLE] {args.tex}:{line} {note}")
    except (OSError, UnicodeError) as exc:
        print(f"[STYLE] Could not read source: {exc}")
        if args.prose_only:
            return 1
    if args.prose_only:
        return 0
    failures = check_paragraphs(args.tex, engine=args.engine, compare_pdf=args.compare_pdf)
    for failure in failures:
        print(failure)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
