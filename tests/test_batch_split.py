"""Tests for fixed-count PDF batch splitting ranges."""

from __future__ import annotations

import io
import unittest
import zipfile

import pymupdf
from pypdf import PdfReader

from pdfquay.core import batch_split_ranges, split_pages_bytes
from pdfquay.web import create_app


class BatchSplitFixture:
    def create_source(self) -> bytes:
        with pymupdf.open() as document:
            for number in range(1, 6):
                page = document.new_page(width=300 + number * 20, height=500)
                page.insert_text((30, 60), f"BATCH-PAGE-{number}")
            document[1].set_rotation(90)
            document[3].set_cropbox(pymupdf.Rect(10, 20, 350, 480))
            output = io.BytesIO()
            document.save(output)
            return output.getvalue()


class BatchSplitTest(BatchSplitFixture, unittest.TestCase):
    def test_ranges_include_final_partial_batch(self):
        self.assertEqual(
            batch_split_ranges(5, 2),
            [(1, 2), (3, 4), (5, 5)],
        )

    def test_ranges_handle_single_page_and_exact_batches(self):
        self.assertEqual(batch_split_ranges(1, 3), [(1, 1)])
        self.assertEqual(batch_split_ranges(6, 2), [(1, 2), (3, 4), (5, 6)])
        self.assertEqual(batch_split_ranges(3, 3), [(1, 3)])

    def test_ranges_reject_non_positive_or_non_integer_values(self):
        for page_count, pages_per_file in (
            (0, 1),
            (-1, 1),
            (1, 0),
            (1, -1),
            (True, 1),
            (1, True),
            (1.0, 1),
            (1, 1.5),
            ("5", 2),
        ):
            with self.subTest(page_count=page_count, pages_per_file=pages_per_file):
                with self.assertRaises(ValueError):
                    batch_split_ranges(page_count, pages_per_file)

    def test_generated_batches_preserve_content_geometry_and_rotation(self):
        source = self.create_source()
        source_document = pymupdf.open(stream=source, filetype="pdf")
        self.addCleanup(source_document.close)
        ranges = batch_split_ranges(source_document.page_count, 2)
        index_groups = [range(start - 1, end) for start, end in ranges]

        results = split_pages_bytes(source, index_groups)

        self.assertEqual(len(results), 3)
        expected_pages = [[0, 1], [2, 3], [4]]
        for result, source_indexes in zip(results, expected_pages, strict=True):
            with self.subTest(source_indexes=source_indexes):
                reader = PdfReader(io.BytesIO(result))
                self.assertEqual(
                    [page.extract_text().strip() for page in reader.pages],
                    [f"BATCH-PAGE-{index + 1}" for index in source_indexes],
                )
                with pymupdf.open(stream=result, filetype="pdf") as batch_document:
                    self.assertEqual(batch_document.page_count, len(source_indexes))
                    for batch_page, source_index in zip(
                        batch_document, source_indexes, strict=True
                    ):
                        source_page = source_document[source_index]
                        self.assertEqual(batch_page.rotation, source_page.rotation)
                        self.assertEqual(
                            tuple(batch_page.mediabox), tuple(source_page.mediabox)
                        )
                        self.assertEqual(
                            tuple(batch_page.cropbox), tuple(source_page.cropbox)
                        )


class BatchSplitWebTest(BatchSplitFixture, unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()
        self.source_data = self.create_source()

    def post_batch_split(self, pages_per_file: str | None):
        data = {
            "file": (io.BytesIO(self.source_data), "sample.pdf"),
        }
        if pages_per_file is not None:
            data["pages_per_file"] = pages_per_file
        return self.client.post(
            "/api/batch-split/download",
            data=data,
            content_type="multipart/form-data",
        )

    def assert_chinese_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIsInstance(response.json.get("error"), str)
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    def test_download_returns_ordered_batches_with_page_ranges_and_metadata(self):
        original_source = self.source_data
        response = self.post_batch_split("2")

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.mimetype, "application/zip")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            self.assertEqual(
                archive.namelist(),
                [
                    "sample_01_1-2.pdf",
                    "sample_02_3-4.pdf",
                    "sample_03_5-5.pdf",
                ],
            )
            source_document = pymupdf.open(
                stream=self.source_data, filetype="pdf"
            )
            self.addCleanup(source_document.close)
            expected_page_indexes = [[0, 1], [2, 3], [4]]
            for name, page_indexes in zip(
                archive.namelist(), expected_page_indexes, strict=True
            ):
                with self.subTest(name=name):
                    batch_bytes = archive.read(name)
                    reader = PdfReader(io.BytesIO(batch_bytes))
                    self.assertEqual(
                        [page.extract_text().strip() for page in reader.pages],
                        [f"BATCH-PAGE-{index + 1}" for index in page_indexes],
                    )
                    with pymupdf.open(
                        stream=batch_bytes, filetype="pdf"
                    ) as batch_document:
                        self.assertEqual(batch_document.page_count, len(page_indexes))
                        for batch_page, source_index in zip(
                            batch_document, page_indexes, strict=True
                        ):
                            source_page = source_document[source_index]
                            self.assertEqual(batch_page.rotation, source_page.rotation)
                            self.assertEqual(
                                tuple(batch_page.mediabox),
                                tuple(source_page.mediabox),
                            )
                            self.assertEqual(
                                tuple(batch_page.cropbox),
                                tuple(source_page.cropbox),
                            )

        larger_batch_response = self.post_batch_split("10")
        self.assertEqual(
            larger_batch_response.status_code,
            200,
            larger_batch_response.get_json(silent=True),
        )
        with zipfile.ZipFile(io.BytesIO(larger_batch_response.data)) as archive:
            self.assertEqual(archive.namelist(), ["sample_01_1-5.pdf"])
            self.assertEqual(
                len(PdfReader(io.BytesIO(archive.read(archive.namelist()[0]))).pages),
                5,
            )
        self.assertEqual(self.source_data, original_source)

    def test_download_rejects_invalid_page_counts_with_chinese_errors(self):
        original_source = self.source_data
        for pages_per_file in (None, "", "0", "-1", "+2", "1.5", "abc", "9" * 5000):
            with self.subTest(pages_per_file=pages_per_file):
                response = self.post_batch_split(pages_per_file)
                self.assert_chinese_error(response)
                if pages_per_file is None:
                    self.assertEqual(response.json["error"], "请填写每卷页数。")
                else:
                    self.assertEqual(
                        response.json["error"],
                        "每卷页数必须是大于或等于 1 的正整数。",
                    )
                self.assertEqual(self.source_data, original_source)


if __name__ == "__main__":
    unittest.main()
