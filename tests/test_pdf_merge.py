"""Tests for merging PDF documents from byte strings."""

from __future__ import annotations

from io import BytesIO
import unittest

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.pdf_merge import merge_pdfs


def create_pdf(markers: list[str]) -> bytes:
    document = pymupdf.open()
    for marker in markers:
        page = document.new_page()
        page.insert_text((72, 72), marker)
    content = document.tobytes()
    document.close()
    return content


class PdfMergeTest(unittest.TestCase):
    def test_merge_preserves_page_content_and_input_order(self):
        first = create_pdf(["FIRST-ONE", "FIRST-TWO"])
        second = create_pdf(["SECOND-ONE"])

        merged = merge_pdfs([first, second])

        self.assertEqual(
            [page.extract_text().strip() for page in PdfReader(BytesIO(merged)).pages],
            ["FIRST-ONE", "FIRST-TWO", "SECOND-ONE"],
        )

    def test_merge_requires_at_least_two_inputs(self):
        with self.assertRaises(ValueError):
            merge_pdfs([create_pdf(["ONLY-PAGE"])])

    def test_merge_rejects_invalid_pdf(self):
        with self.assertRaises(ValueError):
            merge_pdfs([create_pdf(["VALID-PAGE"]), b"not a PDF"])

    def test_merge_rejects_encrypted_pdf(self):
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        writer.encrypt("secret")
        encrypted = BytesIO()
        writer.write(encrypted)

        with self.assertRaises(ValueError):
            merge_pdfs([create_pdf(["VALID-PAGE"]), encrypted.getvalue()])


if __name__ == "__main__":
    unittest.main()
