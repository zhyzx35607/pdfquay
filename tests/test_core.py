"""Small standard-library tests for PDF page extraction."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader

from pdfquay.core import extract_pages, parse_page_ranges


def create_pdf(path: Path, markers: list[str]) -> None:
    document = pymupdf.open()
    for number, marker in enumerate(markers, start=1):
        page = document.new_page(width=500 + number, height=700 + number)
        page.insert_text((72, 72), marker)
    document.save(path)
    document.close()


class CoreSmokeTest(unittest.TestCase):
    def test_page_ranges_preserve_requested_order(self):
        self.assertEqual(parse_page_ranges("3, 1-2,5", 5), [2, 0, 1, 4])
        self.assertEqual(parse_page_ranges("3, 1 - 3, 1", 3), [2, 0, 1, 2, 0])

    def test_page_ranges_reject_invalid_input(self):
        for spec in ("0", "4", "3-1", "", "1,,2", "1,2-4", "1-", "abc"):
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


class ExtractCLITest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "source.pdf"
        self.output = Path(directory.name) / "extracted.pdf"
        create_pdf(self.source, [f"PAGE-{number}" for number in range(1, 5)])

    def extract(self, spec: str, output: Path) -> subprocess.CompletedProcess[str]:
        original = self.source.read_bytes()
        result = subprocess.run(
            [
                sys.executable, "-m", "pdfquay", "extract", self.source,
                "--pages", spec, "--output", output,
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(self.source.read_bytes(), original)
        return result

    def test_extract_preserves_content_size_order_and_duplicates(self):
        for spec, numbers in (("1,3-4", [1, 3, 4]), ("4,1-2,1", [4, 1, 2, 1])):
            with self.subTest(spec=spec):
                output = self.output.with_name(f"extracted-{spec}.pdf")
                result = self.extract(spec, output)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"{len(numbers)} 页", result.stdout)
                with output.open("rb") as stream:
                    pages = PdfReader(stream).pages
                    self.assertEqual(len(pages), len(numbers))
                    for page, number in zip(pages, numbers):
                        self.assertEqual(page.extract_text().strip(), f"PAGE-{number}")
                        self.assertEqual(page.mediabox.width, 500 + number)
                        self.assertEqual(page.mediabox.height, 700 + number)

    def test_invalid_selection_or_pdf_leaves_no_output(self):
        for spec, error in (
            ("1,3-5", r"页码\s*5.*总页数\s*4"), ("3-1", "倒序"), ("1,,2", "无效的页码"),
        ):
            with self.subTest(spec=spec):
                result = self.extract(spec, self.output)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, error)
                self.assertFalse(self.output.exists())

        self.source.write_bytes(b"not a PDF")
        result = self.extract("1", self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.output.exists())

    def test_extract_refuses_to_overwrite_source_or_existing_output(self):
        self.output.write_bytes(b"keep this file")
        for path in (self.source, self.output):
            with self.subTest(path=path):
                result = self.extract("2", path)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.output.read_bytes(), b"keep this file")
