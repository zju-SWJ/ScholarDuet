"""Personal paper conventions shared by generators and final manuscript checks."""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check ordinary two-column LaTeX body paragraphs")
    parser.add_argument("tex", type=Path)
    parser.add_argument("--engine", choices=["pdflatex", "xelatex", "lualatex"], default="pdflatex")
    parser.add_argument("--compare-pdf", action="store_true")
    args = parser.parse_args()
    failures = check_paragraphs(args.tex, engine=args.engine, compare_pdf=args.compare_pdf)
    for failure in failures:
        print(failure)
    raise SystemExit(int(bool(failures)))
