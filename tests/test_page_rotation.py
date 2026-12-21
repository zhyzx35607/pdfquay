"""Web API and optional browser tests for rotating selected PDF pages."""

from __future__ import annotations

import hashlib
import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import pymupdf
from werkzeug.serving import make_server

from pdfquay.web import create_app

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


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

    def post(
        self,
        values: dict | None = None,
        source: bytes | None = None,
        filename: str = "source.pdf",
    ):
        return self.client.post(
            "/api/rotate/download",
            data={
                **(values or {}),
                "file": (
                    io.BytesIO(self.source_data if source is None else source),
                    filename,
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

    def test_download_preserves_readable_chinese_filename(self):
        response = self.post(
            {"ranges": "1", "angle": "90"}, filename="会议材料.pdf"
        )

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        disposition = response.headers["Content-Disposition"]
        self.assertIn("attachment", disposition)
        encoded_name = disposition.split("filename*=UTF-8''", 1)[1]
        self.assertEqual(unquote(encoded_name), "已旋转_会议材料.pdf")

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

    def test_download_rejects_missing_file(self):
        response = self.client.post(
            "/api/rotate/download", data={"ranges": "1", "angle": "90"}
        )

        self.assert_chinese_error(response)

    def test_download_rejects_encrypted_pdf(self):
        with pymupdf.open(stream=self.source_data, filetype="pdf") as document:
            encrypted = document.tobytes(
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                owner_pw="owner-password",
                user_pw="reader-password",
            )

        self.assert_chinese_error(
            self.post({"ranges": "1", "angle": "90"}, encrypted)
        )

    def test_download_reports_oversized_uploads(self):
        with patch("pdfquay.web.MAX_UPLOAD_BYTES", 8):
            response = self.post(
                {"ranges": "1", "angle": "90"},
                b"123456789",
            )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.mimetype, "application/json")
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    @unittest.skipIf(sync_playwright is None, "Playwright is an optional test dependency")
    def test_rotation_summary_shows_selected_page_count_and_angle(self):
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True)
            except Exception as error:
                self.skipTest(f"No compatible Playwright Chromium is available: {error}")

            server = make_server("127.0.0.1", 0, create_app(), threaded=True)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            context = None
            try:
                context = browser.new_context()
                page = context.new_page()
                page.goto(
                    f"http://127.0.0.1:{server.server_port}",
                    wait_until="domcontentloaded",
                )
                page.locator(".tool-tab[data-tool='rotate']").click()
                page.locator("#file-input").set_input_files(str(self.source))
                page.wait_for_function(
                    "document.querySelector('#rotate-ranges').disabled === false"
                )

                ranges = page.locator("#rotate-ranges")
                ranges.fill("5")
                self.assertIn("页码须在 1 到 4 之间", page.locator("#rotate-range-error").text_content())
                self.assertFalse(page.locator("#download-rotated").is_enabled())

                ranges.fill("1,3-4")
                self.assertEqual(page.locator("#rotate-range-error").text_content(), "")
                summary = page.locator("#rotate-summary")
                self.assertEqual(
                    summary.text_content(), "将顺时针旋转 3 页，角度为 90°。"
                )

                page.locator('input[name="rotate-angle"][value="270"] + span').click()
                self.assertEqual(
                    summary.text_content(), "将顺时针旋转 3 页，角度为 270°。"
                )
            finally:
                if context is not None:
                    context.close()
                server.shutdown()
                server_thread.join()
                browser.close()


if __name__ == "__main__":
    unittest.main()
