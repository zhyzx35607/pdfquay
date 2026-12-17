"""Small standard-library tests for PDF page extraction."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.core import extract_pages, parse_page_ranges, rotate_pages_bytes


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

    def test_rotate_bytes_rotates_only_selected_pages_and_preserves_all_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "source.pdf"
            create_pdf(source_path, ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE"])
            source_reader = PdfReader(str(source_path))
            source_writer = PdfWriter()
            for page in source_reader.pages:
                source_writer.add_page(page)
            source_writer.pages[0].rotate(90)
            source_writer.pages[1].rotate(90)
            source_stream = BytesIO()
            source_writer.write(source_stream)
            source = source_stream.getvalue()
            source_hash = hashlib.sha256(source).digest()

            for angle in (90, 180, 270):
                with self.subTest(angle=angle):
                    result = rotate_pages_bytes(source, [0, 2], angle)
                    pages = PdfReader(BytesIO(result)).pages

                    self.assertEqual(len(pages), 3)
                    self.assertEqual(
                        [page.rotation % 360 for page in pages],
                        [(90 + angle) % 360, 90, angle],
                    )
                    self.assertEqual(
                        [page.extract_text().strip() for page in pages],
                        ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE"],
                    )
            self.assertEqual(hashlib.sha256(source).digest(), source_hash)

    def test_rotate_bytes_rejects_invalid_angles_and_page_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "source.pdf"
            create_pdf(source_path, ["PAGE-ONE", "PAGE-TWO"])
            source = source_path.read_bytes()

            for angle in (0, 45, 360):
                with self.subTest(angle=angle), self.assertRaises(ValueError):
                    rotate_pages_bytes(source, [0], angle)
            for pages in ([], [-1], [2], [0, 0]):
                with self.subTest(pages=pages), self.assertRaises(ValueError):
                    rotate_pages_bytes(source, pages, 90)
