"""Small standard-library tests for PDF page extraction."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader

from pdfquay.core import extract_pages, parse_page_ranges


def create_pdf(path: Path, markers: list[str]) -> None:
    document = pymupdf.open()
    for marker in markers:
        page = document.new_page()
        page.insert_text((72, 72), marker)
    document.save(path)
    document.close()


class CoreSmokeTest(unittest.TestCase):
    def test_page_ranges_preserve_requested_order(self):
        self.assertEqual(parse_page_ranges("3, 1-2,5", 5), [2, 0, 1, 4])

    def test_page_ranges_preserve_duplicate_pages(self):
        self.assertEqual(parse_page_ranges("2, 1-2,2", 3), [1, 0, 1, 1])

    def test_page_ranges_reject_invalid_input(self):
        for spec in ("0", "4", "3-1", "", "1,,2"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                parse_page_ranges(spec, 3)

    def test_page_ranges_errors_are_in_chinese(self):
        cases = {
            "": "请至少指定",
            "1,,2": "无效的页码范围",
            "3-1": "不能倒序",
            "4": "超出 PDF",
        }
        for spec, message in cases.items():
            with self.subTest(spec=spec):
                with self.assertRaisesRegex(ValueError, message):
                    parse_page_ranges(spec, 3)

    def test_extract_preserves_source_and_requested_page_order(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            output = Path(directory) / "extracted.pdf"
            create_pdf(source, ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE"])
            source_hash = hashlib.sha256(source.read_bytes()).digest()

            extract_pages(source, output, parse_page_ranges("3,1", 3))

            self.assertEqual(
                [page.extract_text().strip() for page in PdfReader(str(output)).pages],
                ["PAGE-THREE", "PAGE-ONE"],
            )
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), source_hash)

    def test_extract_preserves_duplicate_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            output = Path(directory) / "extracted.pdf"
            create_pdf(source, ["PAGE-ONE", "PAGE-TWO"])

            extract_pages(source, output, [1, 1, 0])

            self.assertEqual(
                [page.extract_text().strip() for page in PdfReader(str(output)).pages],
                ["PAGE-TWO", "PAGE-TWO", "PAGE-ONE"],
            )
