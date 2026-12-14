"""Inspect PDF layout and optionally check where the final body line falls."""
import argparse
from itertools import pairwise
from pathlib import Path

import pymupdf as pdf


def ink_rows(page, box):
    # The raster includes figures and equations, which text extraction alone misses.
    image = page.get_pixmap(clip=box, colorspace=pdf.csGRAY)
    pixels = image.samples
    rows = [i for i in range(image.height)
            if min(pixels[i * image.stride:(i + 1) * image.stride]) < 245]
    return image.height, rows


def column_boxes(page, columns, bounds=None):
    left, right, gutter = bounds or (0, page.rect.width, 0)
    width = (right - left - (columns - 1) * gutter) / columns
    if not (0 <= left < right <= page.rect.width and gutter >= 0 and width > 0):
        raise ValueError("请核对左右版心边界和栏间距")
    for col in range(columns):
        x = left + col * (width + gutter)
        yield pdf.Rect(x, 0, x + width, page.rect.height)


def lone_endings(page, box):
    # Use visual lines, not individual font spans. Keep these hints non-blocking.
    for line in page.get_text("text", clip=box, sort=True).splitlines():
        word = line.strip()
        if (len(word.split()) == 1 and word.endswith((".", "?", "!", "。", "！", "？"))
                and (len(word) <= 2 or not any("\u4e00" <= c <= "\u9fff" for c in word))
                and any(c.isalpha() for c in word)):
            yield word


def inspect_column(page, box):
    height, ink = ink_rows(page, box)
    if not ink:
        return "空栏"
    gap, start = max(((b - a - 1, a + 1) for a, b in pairwise(ink)), default=(0, 0))
    blocks = page.get_text("blocks", clip=box)
    lines, top = max(((len(b[4].strip().splitlines()), round(b[1]))
                      for b in blocks if b[6] == 0), default=(0, 0))
    hints = "、".join(lone_endings(page, box))
    return (f"最长文本块 {lines} 行 @ {top}pt，最大内部空白 {gap}pt @ {start}pt，"
            f"末笔至页底 {height - ink[-1] - 1}pt"
            + (f"，疑似单词独占末行 {hints}" if hints else ""))


# Author preference for final manuscripts, in PDF points (about three lines).
MAX_TAIL_PT = 36


def check_final(doc, limit, bottom, ending, columns=2, bounds=None):
    """Locate a unique phrase on the last counted line, excluding later references."""
    matches = [(p.number + 1, p.rect, hit) for p in doc for hit in p.search_for(ending)]
    if len(matches) != 1:
        raise ValueError("请从正文最后一行选取只出现一次且不跨行的短语")
    number, page, hit = matches[0]
    if not 0 < bottom <= page.height:
        raise ValueError("版心底边须在页面内，单位为 PDF pt")
    if number != limit:
        raise ValueError(f"正文止于第 {number} 页，终稿目标为第 {limit} 页")
    if columns == 2 and hit.x1 <= list(column_boxes(doc[number - 1], columns, bounds))[-1].x0:
        raise ValueError("正文止于左栏，末页右栏尚未用到")
    gap = bottom - hit.y1
    print(f"[FINAL] 正文末行第 {number} 页，距版心底边 {gap:.1f} pt")
    if gap < -4:  # The text bounding box can extend slightly below the baseline.
        raise ValueError("正文末行超出版心底边，请核对版心及排版")
    # Crop at the template bottom so page numbers cannot mask short columns.
    short = []
    for i in range(limit):
        body = doc[i]
        for col, box in enumerate(column_boxes(body, columns, bounds)):
            if (i + 1, col + 1) == (limit, columns):
                tail = gap  # References may start in the same column.
            else:
                box.y1 = bottom
                height, ink = ink_rows(body, box)
                tail = height - ink[-1] - 1 if ink else height
            if tail > MAX_TAIL_PT:
                short.append(f"第 {i + 1} 页第 {col + 1} 栏 {tail:.1f} pt")
    if short:
        raise ValueError(f"栏底留白超过 {MAX_TAIL_PT} pt，" + "、".join(short))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--columns", type=int, choices=(1, 2), default=2)
    ap.add_argument("--bounds", nargs=3, type=float, metavar=("LEFT_PT", "RIGHT_PT", "GUTTER_PT"),
                    help="Use the text area's left and right x coordinates and column gap to exclude margin numbers")
    ap.add_argument("--final", nargs=3, metavar=("PAGES", "BOTTOM_PT", "LAST_WORDS"),
                    help="Check the body page budget using the text bottom from the page top and a unique last-line phrase")
    args = ap.parse_args()
    with pdf.open(args.pdf) as doc:
        if args.final:
            pages, bottom, ending = args.final
            try:
                check_final(doc, int(pages), float(bottom), ending, args.columns, args.bounds)
            except ValueError as exc:
                raise SystemExit(f"[FINAL] {exc}")
        for page in doc:
            for col, box in enumerate(column_boxes(page, args.columns, args.bounds)):
                print(f"第 {page.number + 1} 页第 {col + 1} 栏", inspect_column(page, box))
            if any(font[2] == "Type3" for font in page.get_fonts()):
                print(f"第 {page.number + 1} 页含 Type 3 字体")
