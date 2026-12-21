"""Small standard-library tests for PDF page extraction."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.core import extract_pages, parse_page_ranges, rotate_pages_bytes, rotate_pdf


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

    def test_rotate_adds_to_existing_rotations_and_preserves_page_order(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "source.pdf"
            markers = [f"PAGE-{number}" for number in range(1, 7)]
            original_rotations = [0, 90, 90, 180, 0, 270]
            selected_pages = [5, 3, 2, 0]
            create_pdf(source_path, markers)
            source_reader = PdfReader(str(source_path))
            source_writer = PdfWriter()
            for page, rotation in zip(
                source_reader.pages, original_rotations, strict=True
            ):
                copied_page = source_writer.add_page(page)
                copied_page.rotate(rotation)
            source_stream = BytesIO()
            source_writer.write(source_stream)
            source = source_stream.getvalue()
            source_path.write_bytes(source)
            source_hash = hashlib.sha256(source).digest()

            for angle in (90, 180, 270):
                expected_rotations = [
                    (rotation + angle) % 360
                    if index in selected_pages
                    else rotation
                    for index, rotation in enumerate(original_rotations)
                ]
                for interface in ("bytes", "file"):
                    with self.subTest(angle=angle, interface=interface):
                        if interface == "bytes":
                            result = rotate_pages_bytes(source, selected_pages, angle)
                        else:
                            output_path = Path(directory) / f"rotated-{angle}.pdf"
                            rotate_pdf(source_path, output_path, selected_pages, angle)
                            result = output_path.read_bytes()
                        pages = PdfReader(BytesIO(result)).pages

                        self.assertEqual(len(pages), len(markers))
                        self.assertEqual(
                            [page.rotation % 360 for page in pages],
                            expected_rotations,
                        )
                        self.assertEqual(
                            [page.extract_text().strip() for page in pages], markers
                        )
                        self.assertEqual(
                            hashlib.sha256(source_path.read_bytes()).digest(),
                            source_hash,
                        )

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
