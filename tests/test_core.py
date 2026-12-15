"""Small standard-library tests for PDF page extraction."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader

from pdfquay.core import (
    extract_pages,
    parse_page_ranges,
    parse_split_ranges,
    split_pdf_by_ranges,
)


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

    def test_split_ranges_keep_each_comma_item_as_a_group(self):
        self.assertEqual(
            parse_split_ranges("3, 1-2,5", 5),
            [[2], [0, 1], [4]],
        )

    def test_split_ranges_reject_invalid_input(self):
        for spec in ("0", "4", "3-1", "", "1,,2"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                parse_split_ranges(spec, 3)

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

    def test_split_by_ranges_writes_groups_in_requested_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.pdf"
            output_dir = root / "parts"
            create_pdf(source, ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE", "PAGE-FOUR"])
            source_hash = hashlib.sha256(source.read_bytes()).digest()

            outputs = split_pdf_by_ranges(source, output_dir, "3,1-2,4")

            self.assertEqual(
                [path.name for path in outputs],
                ["split-01.pdf", "split-02.pdf", "split-03.pdf"],
            )
            self.assertEqual(
                [
                    [page.extract_text().strip() for page in PdfReader(str(path)).pages]
                    for path in outputs
                ],
                [["PAGE-THREE"], ["PAGE-ONE", "PAGE-TWO"], ["PAGE-FOUR"]],
            )
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), source_hash)
