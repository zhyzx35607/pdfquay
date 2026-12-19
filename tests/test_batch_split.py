"""Tests for fixed-count PDF batch splitting ranges."""

from __future__ import annotations

import io
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.core import batch_split_ranges, split_pages_bytes


class BatchSplitTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
