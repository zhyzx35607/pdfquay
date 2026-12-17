"""Web API tests for rotating selected PDF pages."""

from __future__ import annotations

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from pdfquay.web import create_app


class PageRotationWebTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / "source.pdf"
        with pymupdf.open() as document:
            for number in range(1, 5):
                page = document.new_page(width=300 + number * 20, height=500)
                page.insert_text((30, 60), f"ROTATE-PAGE-{number}")
            document[1].set_rotation(90)
            document.save(self.source)
        self.source_data = self.source.read_bytes()
        self.source_hash = hashlib.sha256(self.source_data).digest()
        self.client = create_app().test_client()

    def post(self, values: dict | None = None, source: bytes | None = None):
        return self.client.post(
            "/api/rotate/download",
            data={
                **(values or {}),
                "file": (
                    io.BytesIO(self.source_data if source is None else source),
                    "source.pdf",
                ),
            },
            content_type="multipart/form-data",
        )

    def assert_chinese_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIsInstance(response.json.get("error"), str)
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    def test_download_rotates_only_selected_one_based_pages(self):
        response = self.post({"ranges": "3,2", "angle": "90"})

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        with pymupdf.open(stream=response.data, filetype="pdf") as result:
            self.assertEqual(result.page_count, 4)
            self.assertEqual([page.rotation for page in result], [0, 180, 90, 0])
            self.assertEqual(
                [page.get_text().strip() for page in result],
                [f"ROTATE-PAGE-{number}" for number in range(1, 5)],
            )
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).digest(), self.source_hash)

    def test_download_accepts_each_supported_angle(self):
        for angle in (90, 180, 270):
            with self.subTest(angle=angle):
                response = self.post({"ranges": "1", "angle": str(angle)})
                self.assertEqual(response.status_code, 200, response.get_json(silent=True))
                with pymupdf.open(stream=response.data, filetype="pdf") as result:
                    self.assertEqual(result[0].rotation, angle)

    def test_download_rejects_missing_and_invalid_ranges(self):
        for values in (
            {"angle": "90"},
            {"ranges": "", "angle": "90"},
            {"ranges": "0", "angle": "90"},
            {"ranges": "5", "angle": "90"},
            {"ranges": "3-1", "angle": "90"},
            {"ranges": "1,,2", "angle": "90"},
            {"ranges": "1,1", "angle": "90"},
        ):
            with self.subTest(values=values):
                self.assert_chinese_error(self.post(values))

    def test_download_rejects_unsupported_angles(self):
        for angle in ("", "0", "45", "360", "-90", "90.0", "invalid"):
            with self.subTest(angle=angle):
                self.assert_chinese_error(self.post({"ranges": "1", "angle": angle}))

    def test_download_rejects_invalid_pdfs(self):
        for source in (b"not a PDF", b""):
            with self.subTest(source=source):
                self.assert_chinese_error(self.post({"ranges": "1", "angle": "90"}, source))

    def test_download_reports_oversized_uploads(self):
        with patch("pdfquay.web.MAX_UPLOAD_BYTES", 8):
            response = self.post(
                {"ranges": "1", "angle": "90"},
                b"123456789",
            )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.mimetype, "application/json")
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")


if __name__ == "__main__":
    unittest.main()
