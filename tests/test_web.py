"""Small Flask API tests for page-range splitting."""

from __future__ import annotations

import io
import unittest
import zipfile

import pymupdf

from pdfquay.web import create_app


def create_pdf(labels: list[str]) -> bytes:
    """Create a searchable in-memory PDF with one marker on each page."""
    document = pymupdf.open()
    try:
        for label in labels:
            page = document.new_page()
            page.insert_text((72, 72), label)
        return document.tobytes()
    finally:
        document.close()


class SplitApiTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()
        self.source = create_pdf(["PAGE-ONE", "PAGE-TWO", "PAGE-THREE", "PAGE-FOUR"])

    def post_split(self, source: bytes | None = None, *, ranges: str = "1-2,4"):
        return self.client.post(
            "/api/split",
            data={
                "file": (io.BytesIO(self.source if source is None else source), "示例.pdf"),
                "ranges": ranges,
            },
            content_type="multipart/form-data",
        )

    def test_split_returns_zip_with_one_pdf_per_range(self):
        response = self.post_split(ranges="3,1-2,4")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/zip")
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            self.assertEqual(
                archive.namelist(),
                ["split-01.pdf", "split-02.pdf", "split-03.pdf"],
            )
            expected = [
                ["PAGE-THREE"],
                ["PAGE-ONE", "PAGE-TWO"],
                ["PAGE-FOUR"],
            ]
            for filename, labels in zip(archive.namelist(), expected, strict=True):
                with pymupdf.open(stream=archive.read(filename), filetype="pdf") as document:
                    self.assertEqual(document.page_count, len(labels))
                    self.assertEqual(
                        [page.get_text().strip() for page in document], labels
                    )

    def test_split_rejects_invalid_ranges_with_chinese_error(self):
        for ranges in ("1-5", "3-1", "1,,2"):
            with self.subTest(ranges=ranges):
                response = self.post_split(ranges=ranges)

                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json)
                self.assertTrue(response.json["error"])
                self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    def test_split_rejects_bad_pdf_with_json_error(self):
        response = self.post_split(b"not a PDF", ranges="1")

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json)
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")


if __name__ == "__main__":
    unittest.main()
