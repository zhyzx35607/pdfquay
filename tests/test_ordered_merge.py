"""Tests for merging multiple uploaded PDFs in their supplied order."""

from __future__ import annotations

import hashlib
import io
import json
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

    def test_merge_bytes_uses_complete_page_mapping(self):
        first = make_pdf("FIRST-ONE", "FIRST-TWO")
        second = make_pdf("SECOND-ONE")
        source_hashes = [hashlib.sha256(data).digest() for data in (first, second)]
        order = [
            {"file_index": 1, "page": 1},
            {"file_index": 0, "page": 2},
            {"file_index": 0, "page": 1},
        ]

        result = merge_pdfs_bytes([first, second], order=order)

        merged_pages = PdfReader(io.BytesIO(result)).pages
        self.assertEqual(
            [page.extract_text().strip() for page in merged_pages],
            ["SECOND-ONE", "FIRST-TWO", "FIRST-ONE"],
        )
        self.assertEqual(
            [hashlib.sha256(data).digest() for data in (first, second)], source_hashes
        )

    def test_merge_bytes_rejects_invalid_page_mappings(self):
        sources = [make_pdf("FIRST-ONE", "FIRST-TWO"), make_pdf("SECOND-ONE")]
        invalid_orders = (
            ([{"file_index": 0, "page": 1}], "必须包含所有源 PDF 页面"),
            (
                [
                    {"file_index": 0, "page": 1},
                    {"file_index": 0, "page": 1},
                    {"file_index": 1, "page": 1},
                ],
                "重复页面",
            ),
            (
                [
                    {"file_index": 0, "page": 1},
                    {"file_index": 0, "page": 3},
                    {"file_index": 1, "page": 1},
                ],
                "超出源 PDF 范围",
            ),
            (
                [
                    {"file_index": True, "page": 1},
                    {"file_index": 0, "page": 2},
                    {"file_index": 1, "page": 1},
                ],
                "整数 file_index",
            ),
            (
                [
                    {"file_index": 0, "page": 1},
                    {"file_index": 0, "page": 2.0},
                    {"file_index": 1, "page": 1},
                ],
                "整数 file_index",
            ),
        )
        for order, expected in invalid_orders:
            with self.subTest(order=order), self.assertRaisesRegex(ValueError, expected):
                merge_pdfs_bytes(sources, order=order)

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

    def post(
        self,
        endpoint: str,
        uploads: list[tuple[bytes, str]],
        fields: dict[str, str] | None = None,
    ):
        data = {
            "files": [
                (io.BytesIO(content), name) for content, name in uploads
            ]
        }
        data.update(fields or {})
        return self.client.post(
            endpoint,
            data=data,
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

    def test_download_applies_complete_page_mapping(self):
        order = [
            {"file_index": 1, "page": 1},
            {"file_index": 0, "page": 2},
            {"file_index": 0, "page": 1},
        ]

        response = self.post(
            "/api/merge/download",
            [(self.first, "first.pdf"), (self.second, "second.pdf")],
            {"order": json.dumps(order)},
        )

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        merged_pages = PdfReader(io.BytesIO(response.data)).pages
        self.assertEqual(
            [page.extract_text().strip() for page in merged_pages],
            ["SECOND-ONE", "FIRST-TWO", "FIRST-ONE"],
        )

    def test_download_interleaves_two_multipage_pdfs_preserving_every_page(self):
        sources = [
            make_pdf(
                "FIRST-ONE\nFirst document, first page body.\nEnd of first page.",
                "FIRST-TWO\nFirst document, second page body.\nEnd of second page.",
            ),
            make_pdf(
                "SECOND-ONE\nSecond document, first page body.\nEnd of first page.",
                "SECOND-TWO\nSecond document, second page body.\nEnd of second page.",
            ),
        ]
        source_hashes = [hashlib.sha256(source).digest() for source in sources]
        source_texts = [
            [page.extract_text() for page in PdfReader(io.BytesIO(source)).pages]
            for source in sources
        ]
        source_images = []
        for source in sources:
            with pymupdf.open(stream=source, filetype="pdf") as document:
                source_images.append(
                    [page.get_pixmap(alpha=False).tobytes("png") for page in document]
                )

        for references in (
            [(0, 1), (1, 1), (0, 2), (1, 2)],
            [(1, 1), (0, 1), (1, 2), (0, 2)],
        ):
            with self.subTest(references=references):
                order = [
                    {"file_index": file_index, "page": page_number}
                    for file_index, page_number in references
                ]
                response = self.post(
                    "/api/merge/download",
                    [(sources[0], "first.pdf"), (sources[1], "second.pdf")],
                    {"order": json.dumps(order)},
                )

                self.assertEqual(response.status_code, 200, response.get_json(silent=True))
                self.assertEqual(response.mimetype, "application/pdf")
                self.assertIn("attachment", response.headers["Content-Disposition"])
                pages = PdfReader(io.BytesIO(response.data)).pages
                self.assertEqual(len(pages), 4)
                self.assertEqual(
                    [page.extract_text() for page in pages],
                    [source_texts[index][page - 1] for index, page in references],
                )
                with pymupdf.open(stream=response.data, filetype="pdf") as document:
                    self.assertEqual(
                        [page.get_pixmap(alpha=False).tobytes("png") for page in document],
                        [source_images[index][page - 1] for index, page in references],
                    )
                self.assertEqual(
                    [hashlib.sha256(source).digest() for source in sources],
                    source_hashes,
                )

    def test_download_rejects_malformed_and_invalid_page_mappings(self):
        uploads = [(self.first, "first.pdf"), (self.second, "second.pdf")]
        invalid_orders = (
            "not JSON",
            json.dumps([{"file_index": 0, "page": 1}]),
            json.dumps(
                [
                    {"file_index": 0, "page": 1},
                    {"file_index": 0, "page": 1},
                    {"file_index": 1, "page": 1},
                ]
            ),
            json.dumps(
                [
                    {"file_index": 0, "page": 1},
                    {"file_index": 0, "page": 3},
                    {"file_index": 1, "page": 1},
                ]
            ),
        )
        for order in invalid_orders:
            with self.subTest(order=order):
                response = self.post(
                    "/api/merge/download", uploads, {"order": order}
                )
                self.assert_chinese_error(response)

    def test_merge_preview_renders_requested_output_page(self):
        order = [
            {"file_index": 1, "page": 1},
            {"file_index": 0, "page": 2},
            {"file_index": 0, "page": 1},
        ]

        response = self.post(
            "/api/merge/preview",
            [(self.first, "first.pdf"), (self.second, "second.pdf")],
            {"order": json.dumps(order), "page": "2"},
        )

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.mimetype, "image/png")
        self.assertTrue(response.data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(response.headers["X-Page"], "2")
        with pymupdf.open(stream=self.first, filetype="pdf") as document:
            page = document[1]
            scale = min(1200 / page.rect.width, 1200 / page.rect.height)
            expected_png = page.get_pixmap(
                matrix=pymupdf.Matrix(scale, scale), alpha=False
            ).tobytes("png")
        self.assertEqual(response.data, expected_png)

    def test_merge_preview_rejects_invalid_output_page_and_mapping(self):
        uploads = [(self.first, "first.pdf"), (self.second, "second.pdf")]
        complete_order = [
            {"file_index": 0, "page": 1},
            {"file_index": 0, "page": 2},
            {"file_index": 1, "page": 1},
        ]
        for page in ("0", "4", "invalid"):
            with self.subTest(page=page):
                response = self.post(
                    "/api/merge/preview", uploads, {"page": page}
                )
                self.assert_chinese_error(response)
        response = self.post(
            "/api/merge/preview",
            uploads,
            {"order": json.dumps(complete_order[:-1])},
        )
        self.assert_chinese_error(response)

    def test_reordered_files_are_consistent_between_info_and_download(self):
        third = make_pdf("THIRD-ONE", "THIRD-TWO")
        reordered_uploads = [
            (self.second, "second.pdf"),
            (third, "third.pdf"),
            (self.first, "first.pdf"),
        ]

        info_response = self.post("/api/merge/info", reordered_uploads)
        download_response = self.post("/api/merge/download", reordered_uploads)

        self.assertEqual(info_response.status_code, 200, info_response.get_json(silent=True))
        self.assertEqual(
            info_response.json,
            {
                "files": [
                    {"name": "second.pdf", "page_count": 1},
                    {"name": "third.pdf", "page_count": 2},
                    {"name": "first.pdf", "page_count": 2},
                ],
                "total_pages": 5,
            },
        )
        self.assertEqual(download_response.status_code, 200, download_response.get_json(silent=True))
        merged_pages = PdfReader(io.BytesIO(download_response.data)).pages
        self.assertEqual(
            [page.extract_text().strip() for page in merged_pages],
            ["SECOND-ONE", "THIRD-ONE", "THIRD-TWO", "FIRST-ONE", "FIRST-TWO"],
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
