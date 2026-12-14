#!/bin/sh
# Run from any directory. Only --bib requests a public DOI. No model calls.
set -eu
examples=$(CDPATH='' cd "$(dirname "$0")" && pwd)
DUET="$examples/../scripts"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME="$work" PYTHONDONTWRITEBYTECODE=1
cp -R "$examples/paper" "$work/paper"
cd "$work/paper"

# Only a partial note. A later session must know what still needs checking.
python3 "$DUET/reading.py" save example-study v2 <<'JSON'
{"read":"partial","at":"§3","finding":"Checked the metric definition. Appendix and implementation still pending."}
JSON
python3 "$DUET/reading.py" get example-study v2

generate() {
  python3 "$DUET/paper_data.py" --emit rows.tex > rows.tex
  python3 "$DUET/paper_data.py" --emit plot.csv > plot.csv
}
generate
python3 "$DUET/paper_data.py" --verify-claims
cat rows.tex
python3 "$DUET/blind_read.py" main.tex --list

for option in "$@"; do
  case "$option" in
    --bib)
      python3 "$DUET/check_bib.py" add refs.bib 10.1103/PhysRevLett.116.061102
      python3 "$DUET/check_bib.py"
      ;;
    --layout)
      pdflatex -no-shell-escape -halt-on-error -interaction=batchmode main.tex
      pdflatex -no-shell-escape -halt-on-error -interaction=batchmode main.tex
      python3 "$DUET/paper_style.py" main.tex --compare-pdf
      python3 "$DUET/paper_layout.py" main.pdf
      ;;
    *) echo "Usage: sh examples/demo.sh [--bib] [--layout]" >&2; exit 2 ;;
  esac
done

# Editing surrounding prose keeps a self-contained comparison valid.
sed 's/Under the stated rule,/Under this rule,/' "$examples/paper/main.tex" > main.tex
python3 "$DUET/paper_data.py"

# Regenerate the table but deliberately keep the old comparison.
sed 's/"accuracy": 70/"accuracy": 71/' "$examples/paper/results.json" > results.json
generate
if python3 "$DUET/paper_data.py" --verify-claims > check.log 2>&1; then
  echo "The stale claim was missed" >&2
  exit 1
fi
grep -F 'accuracy-gap: check_gap.py did not confirm the claim' check.log || { cat check.log >&2; exit 1; }
echo "OK: the table updated, and the stale claim was blocked."

# The same version produced three different outcomes. Only the first run is in use.
cp -R "$examples/impact" "$work/impact"
cd "$work/impact"
python3 "$DUET/paper_data.py" --verify-impact
python3 "$DUET/paper_data.py" --emit plot.csv > plot.csv
python3 "$DUET/paper_data.py"
sed 's/full.json/partial.json/' "$examples/impact/duet-paper.json" > duet-paper.json
python3 "$DUET/paper_data.py" --emit plot.csv > plot.csv
if python3 "$DUET/paper_data.py" > check.log 2>&1; then
  echo "Reusing a faulty result was missed" >&2
  exit 1
fi
grep -F 'partial.json: affected' check.log || { cat check.log >&2; exit 1; }
echo "OK: the affected result was blocked when reused."
