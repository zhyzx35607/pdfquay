"""双面扫描 PDF 页交错的独立测试。"""

from __future__ import annotations

import io
import unittest

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.duplex_scan import (
    count_pdf_pages,
    interleave_page_pairs,
    interleave_pdfs,
)


def create_pdf(pages: list[tuple[str, float, float, int]]) -> bytes:
    document = pymupdf.open()
    for label, width, height, rotation in pages:
        page = document.new_page(width=width, height=height)
        page.insert_text((36, 48), label)
        page.set_rotation(rotation)
    data = document.tobytes()
    document.close()
    return data


def read_pages(data: bytes) -> list:
    return PdfReader(io.BytesIO(data)).pages


def create_empty_pdf() -> bytes:
    output = io.BytesIO()
    PdfWriter().write(output)
    return output.getvalue()


class DuplexScanTest(unittest.TestCase):
    def setUp(self):
        self.front_pages = [
            ("FRONT-1", 300, 500, 90),
            ("FRONT-2", 600, 400, 0),
            ("FRONT-3", 450, 650, 180),
        ]
        self.back_pages = [
            ("BACK-1", 500, 700, 270),
            ("BACK-2", 350, 800, 90),
        ]
        self.front_pdf = create_pdf(self.front_pages)
        self.back_pdf = create_pdf(self.back_pages)

    def test_count_pdf_pages_reads_real_pdf(self):
        self.assertEqual(count_pdf_pages(self.front_pdf), 3)
        self.assertEqual(count_pdf_pages(self.back_pdf), 2)

    def test_page_pairs_support_equal_or_one_extra_front_page(self):
        self.assertEqual(
            interleave_page_pairs(3, 3), [(1, 1), (2, 2), (3, 3)]
        )
        self.assertEqual(
            interleave_page_pairs(3, 2), [(1, 1), (2, 2), (3, None)]
        )
        self.assertEqual(
            interleave_page_pairs(3, 2, reverse_back=True),
            [(1, 2), (2, 1), (3, None)],
        )

    def test_page_pairs_reject_invalid_counts_and_order(self):
        for counts in ((2, 3), (4, 2), (-1, 0), (1, True), (1.5, 1)):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                interleave_page_pairs(*counts)
        with self.assertRaisesRegex(ValueError, "reverse_back"):
            interleave_page_pairs(1, 1, reverse_back=1)

    def test_interleave_preserves_page_order_content_and_geometry(self):
        output = interleave_pdfs(self.front_pdf, self.back_pdf)
        result_pages = read_pages(output)
        expected_sources = [
            (self.front_pdf, 0, "FRONT-1"),
            (self.back_pdf, 0, "BACK-1"),
            (self.front_pdf, 1, "FRONT-2"),
            (self.back_pdf, 1, "BACK-2"),
            (self.front_pdf, 2, "FRONT-3"),
        ]

        self.assertEqual(len(result_pages), 5)
        for result, (source_pdf, source_index, marker) in zip(
            result_pages, expected_sources, strict=True
        ):
            source = read_pages(source_pdf)[source_index]
            with self.subTest(marker=marker):
                self.assertIn(marker, result.extract_text())
                self.assertEqual(result.rotation, source.rotation)
                self.assertEqual(tuple(result.mediabox), tuple(source.mediabox))
                self.assertEqual(tuple(result.cropbox), tuple(source.cropbox))

    def test_interleave_reverses_back_pages_before_pairing(self):
        reversed_back = interleave_pdfs(
            self.front_pdf, self.back_pdf, reverse_back=True
        )
        text = [page.extract_text().strip() for page in read_pages(reversed_back)]
        self.assertEqual(
            text,
            ["FRONT-1", "BACK-2", "FRONT-2", "BACK-1", "FRONT-3"],
        )

    def test_interleave_rejects_mismatched_or_invalid_pdfs(self):
        with self.assertRaisesRegex(ValueError, "正面 PDF 有 3 页、背面 PDF 有 1 页"):
            interleave_pdfs(self.front_pdf, create_pdf(self.back_pages[:1]))
        with self.assertRaisesRegex(ValueError, "有效"):
            count_pdf_pages(b"")
        with self.assertRaisesRegex(ValueError, "至少需要包含一页"):
            count_pdf_pages(create_empty_pdf())
        with self.assertRaisesRegex(ValueError, "至少需要包含一页"):
            interleave_pdfs(create_empty_pdf(), self.back_pdf)


if __name__ == "__main__":
    unittest.main()
