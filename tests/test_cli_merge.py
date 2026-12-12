"""CLI tests for merging PDF files."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader


def create_pdf(path: Path, marker: str) -> None:
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), marker)
        document.save(path)


def run_merge(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pdfquay", "merge", *arguments],
        capture_output=True,
        text=True,
        timeout=15,
    )


class MergeCliTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.first = root / "first.pdf"
        self.second = root / "second.pdf"
        self.output = root / "merged.pdf"
        create_pdf(self.first, "FIRST")
        create_pdf(self.second, "SECOND")

    def test_merge_preserves_requested_file_order_and_originals(self):
        third = self.first.with_name("third.pdf")
        create_pdf(third, "THIRD")
        sources = [third, self.first, self.second]
        originals = [source.read_bytes() for source in sources]
        result = run_merge(*sources, "--output", self.output)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("已合并", result.stdout)
        pages = PdfReader(str(self.output)).pages
        self.assertEqual([page.extract_text().strip() for page in pages], ["THIRD", "FIRST", "SECOND"])
        self.assertEqual([source.read_bytes() for source in sources], originals)

    def test_output_option_is_required(self):
        result = run_merge(self.first, self.second)
        self.assertEqual(result.returncode, 2)
        self.assertIn("-o", result.stderr)
        self.assertFalse(self.output.exists())

    def test_merge_requires_multiple_files(self):
        result = run_merge(self.first, "-o", self.output)
        self.assertEqual(result.returncode, 2)
        self.assertIn("至少指定两个", result.stderr)
        self.assertFalse(self.output.exists())

    def test_output_cannot_replace_existing_file_or_input(self):
        self.output.write_bytes(b"preserve this existing file")
        for output in (self.output, self.first):
            with self.subTest(output=output):
                original = output.read_bytes()
                result = run_merge(self.first, self.second, "-o", output)
                self.assertEqual(result.returncode, 2)
                self.assertIn("错误：输出文件已存在", result.stderr)
                self.assertEqual(output.read_bytes(), original)

    def test_bad_input_reports_filename_without_creating_output(self):
        invalid = self.first.with_name("invalid.pdf")
        invalid.write_bytes(b"not a PDF")
        missing = self.first.with_name("missing.pdf")
        for source, reason in ((invalid, "无法读取 PDF"), (missing, "找不到输入文件")):
            with self.subTest(source=source):
                result = run_merge(self.first, source, "-o", self.output)
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"错误：{reason}", result.stderr)
                self.assertIn(source.name, result.stderr)
                self.assertFalse(self.output.exists())
        self.assertEqual(invalid.read_bytes(), b"not a PDF")


if __name__ == "__main__":
    unittest.main()
