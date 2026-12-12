"""Small standard-library tests for core PDF operations."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader

from pdfquay.core import extract_pages, merge_pdfs, parse_page_ranges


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

    def test_page_ranges_reject_invalid_input(self):
        for spec in ("0", "4", "3-1", "", "1,,2"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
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

    def test_merge_preserves_input_order_and_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.pdf"
            second = Path(directory) / "second.pdf"
            output = Path(directory) / "merged.pdf"
            create_pdf(first, ["FIRST-PAGE"])
            create_pdf(second, ["SECOND-PAGE", "THIRD-PAGE"])
            source_hashes = [
                hashlib.sha256(path.read_bytes()).digest() for path in (first, second)
            ]

            self.assertEqual(merge_pdfs([second, first], output), output)

            self.assertEqual(
                [page.extract_text().strip() for page in PdfReader(str(output)).pages],
                ["SECOND-PAGE", "THIRD-PAGE", "FIRST-PAGE"],
            )
            self.assertEqual(
                [hashlib.sha256(path.read_bytes()).digest() for path in (first, second)],
                source_hashes,
            )

    def test_merge_rejects_output_that_is_an_input(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            create_pdf(source, ["KEEP-ME"])
            source_bytes = source.read_bytes()

            with self.assertRaisesRegex(ValueError, "输出路径不能覆盖"):
                merge_pdfs([source], source)

            self.assertEqual(source.read_bytes(), source_bytes)

    def test_merge_failure_preserves_existing_output_and_uses_chinese_error(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            missing = Path(directory) / "missing.pdf"
            output = Path(directory) / "merged.pdf"
            create_pdf(source, ["SOURCE"])
            output.write_bytes(b"existing output")

            with self.assertRaisesRegex(ValueError, "无法读取 PDF"):
                merge_pdfs([source, missing], output)

            self.assertEqual(output.read_bytes(), b"existing output")

    def test_merge_write_failure_uses_chinese_error(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            blocked_parent = Path(directory) / "not-a-directory"
            create_pdf(source, ["SOURCE"])
            blocked_parent.write_text("blocking file")

            with self.assertRaisesRegex(ValueError, "无法写入 PDF"):
                merge_pdfs([source], blocked_parent / "merged.pdf")
