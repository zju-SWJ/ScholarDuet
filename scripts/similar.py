"""Find Python expressions with the same structure, ignoring identifier names."""
import argparse
import ast
from pathlib import Path
import subprocess
import sys


def normalized(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            node.id = "_"
        elif isinstance(node, ast.Attribute):
            node.attr = "_"
    return tree


def search(expression, revision=None):
    pattern = normalized(expression).body
    if len(pattern) != 1 or not isinstance(pattern[0], ast.Expr):
        raise ValueError("expected one Python expression")
    wanted = pattern[0].value
    shape = ast.dump(wanted)
    if revision:
        files = subprocess.check_output(["git", "ls-tree", "-rz", "--name-only", revision])
    else:
        files = subprocess.check_output(["git", "ls-files", "-z", "-co", "--exclude-standard"])
    for path in files.decode().split("\0"):
        if not path.endswith(".py"):
            continue
        try:
            source = (subprocess.check_output(["git", "show", f"{revision}:{path}"])
                      if revision else Path(path).read_bytes())
            tree = normalized(source)
        except (SyntaxError, OSError, UnicodeError) as exc:
            print(f"Skipped {path}: {exc}", file=sys.stderr)
            continue
        for node in ast.walk(tree):
            if type(node) is type(wanted) and ast.dump(node) == shape:
                print(f"{path}:{node.lineno}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expression")
    parser.add_argument("--rev", help="Git revision instead of the working tree")
    args = parser.parse_args()
    search(args.expression, args.rev)
