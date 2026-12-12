"""CLI tests for merging PDF files."""

from __future__ import annotations

from contextlib import redirect_stderr
from io import BytesIO, StringIO
from pathlib import Path
import tempfile
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.cli import main


def create_pdf(label: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), label)
    content = document.tobytes()
    document.close()
    return content


def read_labels(path: Path) -> list[str]:
    reader = PdfReader(BytesIO(path.read_bytes()))
    return [page.extract_text().strip() for page in reader.pages]


class MergeCliTest(unittest.TestCase):
    def test_directory_inputs_are_sorted_by_filename(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "b.PDF").write_bytes(create_pdf("B"))
            (directory / "A.pdf").write_bytes(create_pdf("A"))
            (directory / "c.pdf").write_bytes(create_pdf("C"))
            output = directory / "merged.pdf"

            result = main(["merge", str(directory), "-o", str(output)])

            self.assertEqual(result, 0)
            self.assertEqual(read_labels(output), ["A", "B", "C"])

    def test_explicit_inputs_keep_argument_order(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            first = directory / "z-first.pdf"
            second = directory / "a-second.pdf"
            output = directory / "merged.pdf"
            first.write_bytes(create_pdf("FIRST"))
            second.write_bytes(create_pdf("SECOND"))

            result = main(["merge", str(first), str(second), "-o", str(output)])

            self.assertEqual(result, 0)
            self.assertEqual(read_labels(output), ["FIRST", "SECOND"])

    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            first = directory / "first.pdf"
            second = directory / "second.pdf"
            output = directory / "merged.pdf"
            first.write_bytes(create_pdf("FIRST"))
            second.write_bytes(create_pdf("SECOND"))
            original_output = b"keep existing content"
            output.write_bytes(original_output)
            error_output = StringIO()

            with redirect_stderr(error_output):
                result = main(["merge", str(first), str(second), "-o", str(output)])

            self.assertEqual(result, 2)
            self.assertEqual(output.read_bytes(), original_output)
            self.assertIn("不会覆盖", error_output.getvalue())

    def test_directory_without_pdfs_returns_chinese_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "notes.txt").write_text("not a PDF", encoding="utf-8")
            error_output = StringIO()

            with redirect_stderr(error_output):
                result = main(["merge", str(directory), "-o", str(directory / "merged.pdf")])

            self.assertEqual(result, 2)
            self.assertIn("目录中没有 PDF 文件", error_output.getvalue())


if __name__ == "__main__":
    unittest.main()
