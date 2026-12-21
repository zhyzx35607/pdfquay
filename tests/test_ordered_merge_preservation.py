"""Regression tests for PDF page properties preserved by ordered merges."""

from __future__ import annotations

import io
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.core import merge_pdfs_bytes


def make_pdf_pages(*pages: tuple[float, float, int, str]) -> bytes:
    with pymupdf.open() as document:
        for width, height, rotation, marker in pages:
            page = document.new_page(width=width, height=height)
            page.insert_text((30, 60), marker)
            page.set_rotation(rotation)
        return document.tobytes()


class OrderedMergePreservationTest(unittest.TestCase):
    def test_file_order_merge_preserves_page_sizes_and_rotations(self):
        first = make_pdf_pages(
            (310, 470, 0, "FIRST-PORTRAIT"),
            (360, 520, 90, "FIRST-ROTATED"),
        )
        second = make_pdf_pages((640, 420, 270, "SECOND-ROTATED"))

        result = merge_pdfs_bytes([first, second], ["first.pdf", "second.pdf"])

        pages = PdfReader(io.BytesIO(result)).pages
        self.assertEqual(
            [page.extract_text().strip() for page in pages],
            ["FIRST-PORTRAIT", "FIRST-ROTATED", "SECOND-ROTATED"],
        )
        self.assertEqual(
            [
                (round(float(page.mediabox.width)), round(float(page.mediabox.height)), page.rotation)
                for page in pages
            ],
            [(310, 470, 0), (360, 520, 90), (640, 420, 270)],
        )


if __name__ == "__main__":
    unittest.main()
