"""Real-PDF coverage for ordered multi-file merges."""

from __future__ import annotations

import hashlib
import io
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.core import merge_pdfs


class MergeFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def create_pdf(self, name: str, markers: list[str]) -> Path:
        path = self.directory / name
        with pymupdf.open() as document:
            for index, marker in enumerate(markers):
                page = document.new_page(
                    width=300 + index * 25,
                    height=500 + index * 30,
                )
                page.insert_text((30, 60), marker)
            document.save(path)
        return path

    @staticmethod
    def contents(paths: list[Path]) -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in paths}

    def assert_files_unchanged(self, before: dict[Path, bytes]):
        for path, data in before.items():
            with self.subTest(path=path.name):
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(data).digest())


class MergePdfsTest(MergeFixture):
    def test_merges_multiple_pdfs_in_supplied_file_and_page_order(self):
        first = self.create_pdf("first.pdf", ["FIRST-PAGE-1", "FIRST-PAGE-2"])
        second = self.create_pdf("second.pdf", ["SECOND-PAGE-1"])
        third = self.create_pdf("third.pdf", ["THIRD-PAGE-1", "THIRD-PAGE-2"])
        output = self.directory / "merged.pdf"
        inputs = [third, first, second]
        before = self.contents(inputs)

        result = merge_pdfs(inputs, output)

        self.assertEqual(result, output)
        reader = PdfReader(str(output))
        self.assertEqual(
            [page.extract_text().strip() for page in reader.pages],
            [
                "THIRD-PAGE-1",
                "THIRD-PAGE-2",
                "FIRST-PAGE-1",
                "FIRST-PAGE-2",
                "SECOND-PAGE-1",
            ],
        )
        self.assertEqual(len(reader.pages), 5)
        with pymupdf.open(output) as merged:
            self.assertEqual(
                [(round(page.rect.width), round(page.rect.height)) for page in merged],
                [(300, 500), (325, 530), (300, 500), (325, 530), (300, 500)],
            )
        self.assert_files_unchanged(before)

    def test_rejects_corrupt_or_encrypted_input_without_writing_or_mutating(self):
        valid = self.create_pdf("valid.pdf", ["VALID-PAGE"])
        encrypted = self.directory / "encrypted.pdf"
        writer = PdfWriter()
        for page in PdfReader(str(valid)).pages:
            writer.add_page(page)
        writer.encrypt("secret", owner_password="owner-secret")
        with encrypted.open("wb") as stream:
            writer.write(stream)

        for name, data in (("corrupt.pdf", b"not a PDF"),):
            path = self.directory / name
            path.write_bytes(data)
        corrupt = self.directory / "corrupt.pdf"

        for invalid, expected_error in (
            (corrupt, "无法读取 PDF"),
            (encrypted, "不支持加密 PDF"),
        ):
            with self.subTest(invalid=invalid.name):
                output = self.directory / f"merged-{invalid.stem}.pdf"
                before = self.contents([valid, invalid])

                with self.assertRaises(ValueError) as error:
                    merge_pdfs([valid, invalid], output)

                self.assertIn(str(invalid), str(error.exception))
                self.assertIn(expected_error, str(error.exception))
                self.assertFalse(output.exists())
                self.assert_files_unchanged(before)

    def test_rejects_empty_input_and_input_output_alias_without_mutation(self):
        source = self.create_pdf("source.pdf", ["SOURCE-PAGE"])
        original = source.read_bytes()

        with self.assertRaisesRegex(ValueError, "合并至少需要一个 PDF 文件"):
            merge_pdfs([], self.directory / "empty.pdf")
        with self.assertRaisesRegex(ValueError, "输出路径不能覆盖原始 PDF 文件"):
            merge_pdfs([source], source)

        self.assertEqual(source.read_bytes(), original)
        self.assertFalse((self.directory / "empty.pdf").exists())


if __name__ == "__main__":
    unittest.main()
