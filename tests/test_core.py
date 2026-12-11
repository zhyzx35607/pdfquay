"""Small standard-library tests for PDF page extraction."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf

from pdfquay.core import extract_pages, parse_page_ranges


def create_pdf(path: Path, markers: list[str]) -> None:
    with pymupdf.open() as document:
        for marker in markers:
            page = document.new_page()
            page.insert_text((72, 72), marker)
        document.save(path)


class CorePdfTests(unittest.TestCase):
    def test_page_ranges_preserve_requested_order(self) -> None:
        self.assertEqual(parse_page_ranges("3, 1-2,5", 5), [2, 0, 1, 4])

    def test_page_ranges_reject_invalid_values(self) -> None:
        for spec in ("0", "4", "3-1", "", "1,,2"):
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    parse_page_ranges(spec, 3)

    def test_extract_preserves_source_and_requested_page_order(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source.pdf"
            output = Path(temporary) / "extracted.pdf"
            create_pdf(source, ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE"])
            source_hash = hashlib.sha256(source.read_bytes()).digest()

            extract_pages(source, output, parse_page_ranges("3,1", 3))

            with pymupdf.open(output) as document:
                self.assertEqual(
                    [page.get_text().strip() for page in document],
                    ["PAGE-THREE", "PAGE-ONE"],
                )
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), source_hash)


if __name__ == "__main__":
    unittest.main()
