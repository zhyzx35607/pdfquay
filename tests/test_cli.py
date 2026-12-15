"""Tests for the PDFQuay command-line interface."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]


def create_pdf(path: Path, labels: list[str]) -> None:
    with pymupdf.open() as document:
        for label in labels:
            page = document.new_page()
            page.insert_text((72, 72), label)
        document.save(path)


class SplitCliTest(unittest.TestCase):
    def test_split_writes_one_pdf_per_range_in_input_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            output_dir = root / "split-output"
            create_pdf(source, ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE"])

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pdfquay",
                    "split",
                    str(source),
                    "--ranges",
                    "3,1-2",
                    "-o",
                    str(output_dir),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                sorted(path.name for path in output_dir.iterdir()),
                ["split-01.pdf", "split-02.pdf"],
            )
            with pymupdf.open(output_dir / "split-01.pdf") as first:
                self.assertEqual([page.get_text().strip() for page in first], ["PAGE-THREE"])
            with pymupdf.open(output_dir / "split-02.pdf") as second:
                self.assertEqual(
                    [page.get_text().strip() for page in second],
                    ["PAGE-ONE", "PAGE-TWO"],
                )

    def test_split_does_not_overwrite_existing_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.pdf"
            output_dir = root / "split-output"
            output_dir.mkdir()
            existing = output_dir / "split-02.pdf"
            existing.write_bytes(b"keep this file")
            create_pdf(source, ["PAGE-ONE", "PAGE-TWO"])

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pdfquay",
                    "split",
                    str(source),
                    "--ranges",
                    "1,2",
                    "-o",
                    str(output_dir),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 2)
            self.assertIn("不会覆盖", result.stderr)
            self.assertEqual(existing.read_bytes(), b"keep this file")
            self.assertFalse((output_dir / "split-01.pdf").exists())


if __name__ == "__main__":
    unittest.main()
