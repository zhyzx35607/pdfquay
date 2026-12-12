"""Merge API behavior tests using small in-memory PDFs."""

from __future__ import annotations

import io
import unittest
from urllib.parse import unquote

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.web import create_app


def create_pdf(marker: str) -> bytes:
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), marker)
        return document.tobytes()


def create_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("secret")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class MergeWebTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def post_files(self, files):
        return self.client.post(
            "/api/merge",
            data={"files": [(io.BytesIO(content), filename) for content, filename in files]},
            content_type="multipart/form-data",
        )

    def test_merge_download_preserves_upload_order(self):
        response = self.post_files([
            (create_pdf("SECOND-FILE"), "second.pdf"),
            (create_pdf("FIRST-FILE"), "first.pdf"),
        ])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("已合并.pdf", unquote(response.headers["Content-Disposition"]))
        reader = PdfReader(io.BytesIO(response.data))
        self.assertEqual(len(reader.pages), 2)
        self.assertIn("SECOND-FILE", reader.pages[0].extract_text())
        self.assertIn("FIRST-FILE", reader.pages[1].extract_text())

    def test_merge_requires_at_least_two_files(self):
        for files in ([], [(create_pdf("ONLY"), "only.pdf")]):
            with self.subTest(file_count=len(files)):
                response = self.post_files(files)
                self.assertEqual(response.status_code, 400)
                self.assertIn("至少选择两个", response.json["error"])

    def test_merge_rejects_encrypted_and_invalid_pdfs_in_chinese(self):
        empty = io.BytesIO()
        PdfWriter().write(empty)
        for data, expected in (
            (create_encrypted_pdf(), "加密 PDF"),
            (b"not a PDF", "无法读取 PDF"),
            (empty.getvalue(), "没有可处理的页面"),
        ):
            with self.subTest(expected=expected):
                response = self.post_files([
                    (data, "invalid.pdf"), (create_pdf("OTHER"), "other.pdf"),
                ])
                self.assertEqual(response.status_code, 400)
                self.assertIn(expected, response.json["error"])
                self.assertIn("invalid.pdf", response.json["error"])

    def test_merge_enforces_total_upload_limit(self):
        first, second = create_pdf("FIRST"), create_pdf("SECOND")
        self.client.application.config["MAX_CONTENT_LENGTH"] = len(first) + len(second) - 1
        response = self.post_files([(first, "first.pdf"), (second, "second.pdf")])

        self.assertEqual(response.status_code, 413)
        self.assertIn("总大小", response.json["error"])


if __name__ == "__main__":
    unittest.main()
