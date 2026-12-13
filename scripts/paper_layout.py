"""Locate long text blocks and white gaps in a rendered PDF. Advisory only."""
import argparse
from itertools import pairwise
from pathlib import Path

import pymupdf as pdf


def inspect_column(page, box):
    # The raster includes figures and equations, which text extraction alone misses.
    image = page.get_pixmap(clip=box, colorspace=pdf.csGRAY)
    pixels = image.samples
    ink = [i for i in range(image.height)
           if min(pixels[i * image.stride:(i + 1) * image.stride]) < 245]
    if not ink:
        return "空栏"
    gap, start = max(((b - a - 1, a + 1) for a, b in pairwise(ink)), default=(0, 0))
    blocks = page.get_text("blocks", clip=box)
    lines, top = max(((len(b[4].strip().splitlines()), round(b[1]))
                      for b in blocks if b[6] == 0), default=(0, 0))
    return (f"最长文本块 {lines} 行 @ {top}pt，最大内部空白 {gap}pt @ {start}pt，"
            f"末笔至页底 {image.height - ink[-1] - 1}pt")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--columns", type=int, choices=(1, 2), default=2)
    args = ap.parse_args()
    with pdf.open(args.pdf) as doc:
        for page in doc:
            width = page.rect.width / args.columns
            for col in range(args.columns):
                box = pdf.Rect(col * width, 0, (col + 1) * width, page.rect.height)
                print(f"第 {page.number + 1} 页第 {col + 1} 栏", inspect_column(page, box))
            if any(font[2] == "Type3" for font in page.get_fonts()):
                print(f"第 {page.number + 1} 页含 Type 3 字体")
