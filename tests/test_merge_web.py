"""Tests for merging PDFs through the web API."""

from __future__ import annotations

from io import BytesIO
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.web import create_app


def create_pdf(label: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), label)
    content = document.tobytes()
    document.close()
    return content


class MergeWebTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_merge_download_keeps_uploaded_file_order(self):
        response = self.client.post(
            "/api/merge",
            data={
                "files": [
                    (BytesIO(create_pdf("SECOND")), "second.pdf"),
                    (BytesIO(create_pdf("FIRST")), "first.pdf"),
                ]
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("attachment", response.headers["Content-Disposition"].lower())
        self.assertEqual(
            [page.extract_text().strip() for page in PdfReader(BytesIO(response.data)).pages],
            ["SECOND", "FIRST"],
        )

    def test_merge_requires_at_least_two_files(self):
        for files in ([], [(BytesIO(create_pdf("ONLY")), "only.pdf")]):
            with self.subTest(count=len(files)):
                response = self.client.post(
                    "/api/merge", data={"files": files}, content_type="multipart/form-data"
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("至少选择两个 PDF", response.json["error"])

    def test_merge_reports_invalid_pdf(self):
        response = self.client.post(
            "/api/merge",
            data={
                "files": [
                    (BytesIO(create_pdf("VALID")), "valid.pdf"),
                    (BytesIO(b"not a PDF"), "broken.pdf"),
                ]
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("无法读取 PDF", response.json["error"])


if __name__ == "__main__":
    unittest.main()
