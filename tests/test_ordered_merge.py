"""Tests for merging multiple uploaded PDFs in their supplied order."""

from __future__ import annotations

import hashlib
import io
import unittest
from unittest.mock import patch

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.core import merge_pdfs_bytes
from pdfquay.web import create_app


def make_pdf(*markers: str) -> bytes:
    with pymupdf.open() as document:
        for marker in markers:
            page = document.new_page()
            page.insert_text((72, 72), marker)
        return document.tobytes()


def make_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_page(PdfReader(io.BytesIO(make_pdf("ENCRYPTED"))).pages[0])
    writer.encrypt("password")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class OrderedMergeCoreTest(unittest.TestCase):
    def test_merge_bytes_preserves_file_and_page_order_without_mutating_sources(self):
        first = make_pdf("FIRST-ONE", "FIRST-TWO")
        second = make_pdf("SECOND-ONE")
        source_hashes = [hashlib.sha256(data).digest() for data in (first, second)]

        result = merge_pdfs_bytes([first, second], ["first.pdf", "second.pdf"])

        self.assertTrue(result.startswith(b"%PDF-"))
        merged_pages = PdfReader(io.BytesIO(result)).pages
        self.assertEqual(len(merged_pages), 3)
        self.assertEqual(
            [page.extract_text().strip() for page in merged_pages],
            ["FIRST-ONE", "FIRST-TWO", "SECOND-ONE"],
        )
        self.assertEqual(
            [hashlib.sha256(data).digest() for data in (first, second)], source_hashes
        )

    def test_merge_bytes_rejects_fewer_than_two_files_and_invalid_documents(self):
        for sources, names, expected in (
            ([], [], "合并至少需要两个 PDF 文件"),
            ([make_pdf("ONE")], ["one.pdf"], "合并至少需要两个 PDF 文件"),
            ([b"bad PDF", make_pdf("TWO")], ["broken.pdf", "two.pdf"], "broken.pdf"),
            ([make_encrypted_pdf(), make_pdf("TWO")], ["locked.pdf", "two.pdf"], "locked.pdf"),
        ):
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, expected):
                merge_pdfs_bytes(sources, names)


class OrderedMergeWebTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()
        self.first = make_pdf("FIRST-ONE", "FIRST-TWO")
        self.second = make_pdf("SECOND-ONE")

    def post(self, endpoint: str, uploads: list[tuple[bytes, str]]):
        return self.client.post(
            endpoint,
            data={
                "files": [
                    (io.BytesIO(content), name) for content, name in uploads
                ]
            },
            content_type="multipart/form-data",
        )

    def assert_chinese_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.mimetype, "application/json")
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    def test_info_reports_ordered_file_page_counts(self):
        response = self.post(
            "/api/merge/info", [(self.first, "first.pdf"), (self.second, "second.pdf")]
        )

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(
            response.json,
            {
                "files": [
                    {"name": "first.pdf", "page_count": 2},
                    {"name": "second.pdf", "page_count": 1},
                ],
                "total_pages": 3,
            },
        )

    def test_download_merges_files_in_order_as_attachment(self):
        response = self.post(
            "/api/merge/download", [(self.second, "second.pdf"), (self.first, "first.pdf")]
        )

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        merged_pages = PdfReader(io.BytesIO(response.data)).pages
        self.assertEqual(len(merged_pages), 3)
        self.assertEqual(
            [page.extract_text().strip() for page in merged_pages],
            ["SECOND-ONE", "FIRST-ONE", "FIRST-TWO"],
        )

    def test_routes_reject_missing_single_invalid_and_encrypted_uploads(self):
        for endpoint in ("/api/merge/info", "/api/merge/download"):
            for uploads in (
                [],
                [(self.first, "first.pdf")],
                [(b"not a PDF", "broken.pdf"), (self.second, "second.pdf")],
                [(make_encrypted_pdf(), "locked.pdf"), (self.second, "second.pdf")],
            ):
                with self.subTest(endpoint=endpoint, count=len(uploads)):
                    response = self.post(endpoint, uploads)
                    self.assert_chinese_error(response)
                    if uploads and uploads[0][1] in ("broken.pdf", "locked.pdf"):
                        self.assertIn(uploads[0][1], response.json["error"])

    def test_upload_limit_counts_file_bytes_and_allows_multipart_overhead(self):
        with patch("pdfquay.web.MAX_UPLOAD_BYTES", 8):
            client = create_app().test_client()
            exact_limit = client.post(
                "/api/merge/info",
                data={
                    "files": [
                        (io.BytesIO(b"1234"), "first.pdf"),
                        (io.BytesIO(b"5678"), "second.pdf"),
                    ]
                },
                content_type="multipart/form-data",
            )
            over_limit = client.post(
                "/api/merge/info",
                data={
                    "files": [
                        (io.BytesIO(b"1234"), "first.pdf"),
                        (io.BytesIO(b"56789"), "second.pdf"),
                    ]
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(exact_limit.status_code, 400)
        self.assertIn("first.pdf", exact_limit.json["error"])
        self.assertNotIn("总大小", exact_limit.json["error"])
        self.assertEqual(over_limit.status_code, 400)
        self.assertIn("总大小超过 50 MiB", over_limit.json["error"])


if __name__ == "__main__":
    unittest.main()
