"""Final-page checks use the body endpoint, independent of references and folios."""
import unittest
from importlib.util import find_spec

if find_spec("pymupdf"):
    import pymupdf
    from paper_layout import check_final, column_boxes, lone_endings


@unittest.skipUnless(find_spec("pymupdf"), "requires PyMuPDF")
class FinalLayoutTests(unittest.TestCase):
    def test_visual_lines_in_numbered_columns(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            page.insert_text((50, 640), "A longer sen-")
            page.insert_text((50, 655), "tence.")
            page.insert_text((320, 655), "Another sentence.")
            page.insert_text((320, 705), "Last line.")
            for x in (15, 295, 580):
                page.insert_text((x, 705), "42")
            bounds = (45, 555, 30)
            left, right = column_boxes(page, 2, bounds)
            self.assertEqual(list(lone_endings(page, left)), ["tence."])
            self.assertEqual(list(lone_endings(page, right)), [])
            with self.assertRaisesRegex(ValueError, "第 1 页第 1 栏"):
                check_final(doc, 1, 715, "Last line.", bounds=bounds)

    def test_short_columns_before_the_end(self):
        with pymupdf.open() as doc:
            first = doc.new_page(width=600, height=800)
            first.insert_text((50, 660), "Short column.")
            first.insert_text((50, 740), "Footer")
            first.insert_text((320, 700), "Full column.")
            last = doc.new_page(width=600, height=800)
            last.insert_text((320, 700), "Final line.")
            with self.assertRaisesRegex(ValueError, "第 1 页第 1 栏.*第 2 页第 1 栏"):
                check_final(doc, 2, 715, "Final line.")
            for page in doc:
                page.draw_rect((50, 680, 240, 705))
            check_final(doc, 2, 715, "Final line.")

    def test_only_counted_text_fills_the_page(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            page.insert_text((320, 400), "Early ending.")
            page.insert_text((320, 710), "References")
            page.insert_text((300, 760), "1")
            with self.assertRaisesRegex(ValueError, "留白"):
                check_final(doc, 1, 715, "Early ending.")
            page.insert_text((50, 705), "Left ending.")
            with self.assertRaisesRegex(ValueError, "左栏"):
                check_final(doc, 1, 715, "Left ending.")
            check_final(doc, 1, 715, "Left ending.", columns=1)
            with self.assertRaisesRegex(ValueError, "短语"):
                check_final(doc, 1, 715, "ending.")
            page.insert_text((320, 730), "Overflow.")
            with self.assertRaisesRegex(ValueError, "超出"):
                check_final(doc, 1, 715, "Overflow.")
            page.insert_text((320, 700), "Body.")
            page = doc.new_page(width=600, height=800)
            page.insert_text((320, 700), "Right ending.")
            page.insert_text((50, 710), "Left column.")
            for limit in (1, 3):
                with self.assertRaisesRegex(ValueError, "目标"):
                    check_final(doc, limit, 715, "Right ending.")
            check_final(doc, 2, 715, "Right ending.")
