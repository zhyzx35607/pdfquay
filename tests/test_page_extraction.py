"""Real-PDF coverage for extracting one ordered PDF, including duplicate pages."""

from __future__ import annotations

import hashlib
import io
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

import pymupdf
from pypdf import PdfReader, PdfWriter
from werkzeug.serving import make_server

from pdfquay.core import (
    extract_pages,
    extract_pages_bytes,
    parse_page_ranges,
    split_pages_bytes,
)
from pdfquay.web import create_app

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


ROOT = Path(__file__).resolve().parents[1]


class ExtractionFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.source = self.directory / "source.pdf"
        with pymupdf.open() as document:
            for number in range(1, 6):
                page = document.new_page(width=300 + number * 20, height=500)
                page.draw_rect(page.rect, color=None, fill=(number / 10, 0.2, 0.3))
                page.insert_text((30, 60), f"EXTRACT-PAGE-{number}")
            document[1].set_rotation(90)
            document[3].set_cropbox(pymupdf.Rect(10, 20, 350, 480))
            document.save(self.source)
        self.source_data = self.source.read_bytes()
        self.source_hash = hashlib.sha256(self.source_data).digest()

    def assert_source_unchanged(self):
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).digest(), self.source_hash)

    def assert_extracted_pages(self, result: bytes, page_numbers: list[int]):
        self.assertTrue(result.startswith(b"%PDF-"))
        reader = PdfReader(io.BytesIO(result))
        self.assertEqual(
            [page.extract_text().strip() for page in reader.pages],
            [f"EXTRACT-PAGE-{number}" for number in page_numbers],
        )
        with pymupdf.open(stream=result, filetype="pdf") as extracted:
            with pymupdf.open(self.source) as original:
                self.assertEqual(extracted.page_count, len(page_numbers))
                for page, source_number in zip(extracted, page_numbers):
                    source_page = original[source_number - 1]
                    self.assertEqual(page.rotation, source_page.rotation)
                    self.assertEqual(tuple(page.mediabox), tuple(source_page.mediabox))
                    self.assertEqual(tuple(page.cropbox), tuple(source_page.cropbox))
        self.assert_source_unchanged()

    def encrypted_pdf(self, password: str = "secret") -> bytes:
        writer = PdfWriter()
        for page in PdfReader(io.BytesIO(self.source_data)).pages:
            writer.add_page(page)
        writer.encrypt(password, owner_password="owner-secret")
        output = io.BytesIO()
        writer.write(output)
        return output.getvalue()


class PageExtractionCoreTest(ExtractionFixture):
    def test_ranges_support_intervals_single_pages_and_written_order(self):
        self.assertEqual(parse_page_ranges("2-4,1,3", 5), [1, 2, 3, 0, 2])
        self.assertEqual(parse_page_ranges("4", 5), [3])
        # Repeated selections are intentional and preserve their output position.
        self.assertEqual(parse_page_ranges("2,2", 5), [1, 1])

    def test_ranges_reject_empty_malformed_and_out_of_range_values(self):
        for spec in ("", "1,,2", "3-1", "6"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                parse_page_ranges(spec, 5)

        with self.assertRaisesRegex(ValueError, r"[\u4e00-\u9fff]"):
            parse_page_ranges("9" * 5000, 5)

    def test_file_extraction_preserves_order_duplicates_and_geometry(self):
        output = self.directory / "extracted.pdf"
        pages = parse_page_ranges("5,2,2,1-2", 5)

        extract_pages(self.source, output, pages)

        self.assert_extracted_pages(output.read_bytes(), [5, 2, 2, 1, 2])

    def test_single_page_extraction_preserves_crop_geometry(self):
        output = self.directory / "single-page.pdf"

        extract_pages(self.source, output, [3])

        self.assert_extracted_pages(output.read_bytes(), [4])

    def test_file_extraction_rejects_invalid_indexes_without_writing(self):
        output = self.directory / "extracted.pdf"
        for pages in ([], [-1], [5], [True], [1.0], ["1"]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                extract_pages(self.source, output, pages)
            self.assertFalse(output.exists())
        self.assert_source_unchanged()

    def test_file_extraction_refuses_to_overwrite_source(self):
        with self.assertRaises(ValueError):
            extract_pages(self.source, self.source, [0])

        self.assert_source_unchanged()

    def test_ranges_and_bytes_preserve_order_duplicates_and_geometry(self):
        pages = parse_page_ranges(" 5, 2, 2, 1 - 2 ", 5)
        self.assertEqual(pages, [4, 1, 1, 0, 1])
        self.assert_extracted_pages(
            extract_pages_bytes(self.source_data, pages), [5, 2, 2, 1, 2]
        )

    def test_split_bytes_writes_each_page_group_as_separate_pdf(self):
        results = split_pages_bytes(self.source_data, [[0, 1], [3, 4]])

        self.assertEqual(len(results), 2)
        self.assert_extracted_pages(results[0], [1, 2])
        self.assert_extracted_pages(results[1], [4, 5])

    def test_split_bytes_rejects_empty_groups_and_out_of_range_indexes(self):
        for ranges in ([], [[]], [[5]]):
            with self.subTest(ranges=ranges), self.assertRaises(ValueError):
                split_pages_bytes(self.source_data, ranges)
        self.assert_source_unchanged()

    def test_bytes_reject_invalid_indexes(self):
        for pages in ([], [-1], [5], [True], [1.0], ["1"]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                extract_pages_bytes(self.source_data, pages)
        self.assert_source_unchanged()

    def test_bytes_reject_invalid_and_encrypted_pdfs(self):
        for data in (b"", b"not a PDF", self.encrypted_pdf(), self.encrypted_pdf("")):
            with self.subTest(signature=data[:16]), self.assertRaises(ValueError):
                extract_pages_bytes(data, [0])
        self.assert_source_unchanged()


class PageExtractionCliTest(ExtractionFixture):
    def extract(self, output: Path, pages: str = "5,2,2,1-2"):
        return subprocess.run(
            [
                sys.executable, "-m", "pdfquay", "extract-pages", str(self.source),
                "--pages", pages, "-o", str(output),
            ],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )

    def test_cli_writes_one_pdf_in_requested_order(self):
        output = self.directory / "extracted.pdf"
        result = self.extract(output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_extracted_pages(output.read_bytes(), [5, 2, 2, 1, 2])

    def test_cli_rejects_bad_ranges_without_writing_output(self):
        output = self.directory / "extracted.pdf"
        for pages in ("", "0", "6", "3-1", "1,,2", "one", "1.5"):
            with self.subTest(pages=pages):
                result = self.extract(output, pages)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("错误", result.stderr)
                self.assertFalse(output.exists())
                self.assert_source_unchanged()

    def test_cli_refuses_source_existing_output_and_missing_parent(self):
        existing = self.directory / "existing.pdf"
        existing.write_bytes(b"existing output must not change")
        missing_parent = self.directory / "missing" / "extracted.pdf"
        for output in (self.source, existing, missing_parent):
            with self.subTest(output=output):
                result = self.extract(output)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("错误", result.stderr)
                self.assert_source_unchanged()
        self.assertEqual(existing.read_bytes(), b"existing output must not change")
        self.assertFalse(missing_parent.parent.exists())


class PageExtractionWebTest(ExtractionFixture):
    def setUp(self):
        super().setUp()
        self.client = create_app().test_client()

    def post(self, endpoint: str, values: dict | None = None, source: bytes | None = None):
        return self.client.post(
            endpoint,
            data={
                **(values or {}),
                "file": (io.BytesIO(self.source_data if source is None else source), "source.pdf"),
            },
            content_type="multipart/form-data",
        )

    def assert_chinese_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIsInstance(response.json.get("error"), str)
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    def test_info_normalizes_ranges_without_sorting_or_removing_duplicates(self):
        response = self.post("/api/extract/info", {"ranges": " 5, 2, 2, 1 - 2 "})
        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.json["page_count"], 5)
        self.assertEqual(response.json["pages"], [5, 2, 2, 1, 2])
        self.assert_source_unchanged()

    def test_download_routes_return_one_pdf_with_order_and_duplicates(self):
        for endpoint, field in (
            ("/api/extract/download", "ranges"),
            ("/api/extract-pages", "pages"),
        ):
            with self.subTest(endpoint=endpoint):
                response = self.post(endpoint, {field: "5,2,2,1-2"})
                self.assertEqual(response.status_code, 200, response.get_json(silent=True))
                self.assertEqual(response.mimetype, "application/pdf")
                self.assertIn("attachment", response.headers["Content-Disposition"])
                self.assert_extracted_pages(response.data, [5, 2, 2, 1, 2])

    def test_split_download_returns_zip_with_one_pdf_per_repeated_range(self):
        response = self.post(
            "/api/split/download", {"ranges": ["5,2,2,1-2", "4,5"]}
        )

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.mimetype, "application/zip")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            self.assertEqual(archive.namelist(), ["source_01.pdf", "source_02.pdf"])
            self.assert_extracted_pages(archive.read("source_01.pdf"), [5, 2, 2, 1, 2])
            self.assert_extracted_pages(archive.read("source_02.pdf"), [4, 5])
        self.assert_source_unchanged()

    def test_split_download_rejects_missing_and_invalid_ranges_with_chinese_json(self):
        for values in (
            {}, {"ranges": "1,,2"}, {"ranges": "6"},
            {"ranges": ["1-2", ""]},
            {"ranges": ["1-2", "1,,2"]},
            {"ranges": ["1-2", "6"]},
        ):
            with self.subTest(values=values):
                response = self.post("/api/split/download", values)
                self.assert_chinese_error(response)
                self.assert_source_unchanged()

    def test_download_rejects_invalid_ranges_with_chinese_json(self):
        for endpoint, field in (
            ("/api/extract/download", "ranges"),
            ("/api/extract-pages", "pages"),
        ):
            for pages in ("", "0", "6", "3-1", "1,,2", "1.5", "9" * 5000):
                with self.subTest(endpoint=endpoint, pages=pages):
                    response = self.post(endpoint, {field: pages})
                    self.assert_chinese_error(response)
                    if pages == "6":
                        self.assertEqual(response.json["error"], "页码 6 超出 PDF 的总页数 5。")
                    self.assert_source_unchanged()

    def test_routes_reject_missing_invalid_and_encrypted_uploads(self):
        for endpoint in (
            "/api/extract/info", "/api/extract/preview",
            "/api/extract/download", "/api/extract-pages",
            "/api/split/download",
        ):
            with self.subTest(endpoint=endpoint, source="missing"):
                self.assert_chinese_error(self.client.post(endpoint, data={"ranges": "1", "pages": "1"}))
            for source in (b"not a PDF", self.encrypted_pdf(), self.encrypted_pdf("")):
                with self.subTest(endpoint=endpoint, signature=source[:16]):
                    self.assert_chinese_error(
                        self.post(endpoint, {"ranges": "1", "pages": "1"}, source)
                    )
        self.assert_source_unchanged()

    def test_preview_uses_output_position_to_select_original_page(self):
        for position, source_number in ((1, 5), (2, 2), (3, 2)):
            with self.subTest(position=position):
                response = self.post(
                    "/api/extract/preview", {"ranges": "5,2,2,1-2", "page": str(position)}
                )
                self.assertEqual(response.status_code, 200, response.get_json(silent=True))
                self.assertEqual(response.mimetype, "image/png")
                self.assertTrue(response.data.startswith(b"\x89PNG\r\n\x1a\n"))
                actual = pymupdf.Pixmap(response.data)
                with pymupdf.open(self.source) as original:
                    source_page = original[source_number - 1]
                    expected = source_page.get_pixmap(alpha=False)
                    self.assertEqual(
                        actual.pixel(actual.width // 2, actual.height // 2),
                        expected.pixel(expected.width // 2, expected.height // 2),
                    )
                    self.assertAlmostEqual(
                        actual.width / actual.height,
                        source_page.rect.width / source_page.rect.height,
                        delta=0.005,
                    )
        self.assert_source_unchanged()

    def test_preview_rejects_out_of_range_output_positions(self):
        for position in ("0", "4", "bad"):
            with self.subTest(position=position):
                self.assert_chinese_error(self.post(
                    "/api/extract/preview", {"ranges": "5,2,2", "page": position}
                ))


@unittest.skipIf(sync_playwright is None, "Playwright is an optional test dependency")
class PageExtractionBrowserTest(ExtractionFixture):
    def test_changed_range_discards_an_in_flight_download(self):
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
                page.locator(".tool-tab[data-tool='extract']").click()
                page.locator("#file-input").set_input_files(str(self.source))
                page.wait_for_function(
                    "document.querySelector('#download-extracted').disabled === false"
                )

                pending_downloads = []
                downloads = []
                page.route(
                    "**/api/extract/download",
                    lambda route: pending_downloads.append(route),
                )
                page.on("download", lambda download: downloads.append(download))
                page.locator("#download-extracted").click()
                self.assertEqual(len(pending_downloads), 1)

                page.locator("#extract-ranges").fill("2")
                page.wait_for_function(
                    "document.querySelector('#page-count').textContent.trim() === '1 个输出页面'"
                )
                pending_downloads[0].fulfill(
                    status=200,
                    content_type="application/pdf",
                    body=extract_pages_bytes(self.source_data, [0, 1, 2, 3, 4]),
                )

                page.wait_for_function(
                    "document.querySelector('#download-extracted').disabled === false"
                )
                page.wait_for_timeout(100)
                self.assertEqual(downloads, [])
                self.assertEqual(page.locator("#extract-ranges").input_value(), "2")
                self.assertEqual(
                    page.locator("#extract-page-list li").all_text_contents(),
                    ["输出第 1 页，原 PDF 第 2 页"],
                )
            finally:
                if context is not None:
                    context.close()
                server.shutdown()
                server_thread.join()
                browser.close()


if __name__ == "__main__":
    unittest.main()
