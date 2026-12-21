from __future__ import annotations

import hashlib
from io import BytesIO
import unittest

import pymupdf
from pypdf import PdfReader, PdfWriter

from pdfquay.core import fit_pages_to_a4_bytes
from pdfquay.web import create_app


_A4_WIDTH = 595.2756
_A4_HEIGHT = 841.8898
_PAGE_SPECS = (
    (380, 560, 0),
    (720, 450, 90),
    (500, 690, 270),
)
_CORNERS = ("TL", "TR", "BL", "BR")


def _make_pdf_with_corner_marks() -> bytes:
    with pymupdf.open() as document:
        for page_number, (width, height, rotation) in enumerate(_PAGE_SPECS, start=1):
            page = document.new_page(width=width, height=height)
            page.set_cropbox(pymupdf.Rect(18, 22, width - 18, height - 22))
            visible_width = page.rect.width
            visible_height = page.rect.height
            marks = (
                (20, 28, f"P{page_number:02d}-TL"),
                (visible_width - 75, 28, f"P{page_number:02d}-TR"),
                (20, visible_height - 18, f"P{page_number:02d}-BL"),
                (visible_width - 75, visible_height - 18, f"P{page_number:02d}-BR"),
            )
            for x, y, label in marks:
                page.insert_text((x, y), label, fontsize=11)
            page.set_rotation(rotation)
        output = BytesIO()
        document.save(output)
        return output.getvalue()


def _make_encrypted_pdf(source: bytes) -> bytes:
    reader = PdfReader(BytesIO(source))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt("secret")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class A4PrintCopyAssertions:
    def assert_fitted_pdf(self, result: bytes, orientation: str):
        target_width, target_height = (
            (_A4_WIDTH, _A4_HEIGHT)
            if orientation == "portrait"
            else (_A4_HEIGHT, _A4_WIDTH)
        )
        expected_mark_order = [
            f"P{page_number:02d}-{corner}"
            for page_number in range(1, len(_PAGE_SPECS) + 1)
            for corner in _CORNERS
        ]
        actual_mark_order = []

        with pymupdf.open(stream=result, filetype="pdf") as document:
            self.assertEqual(document.page_count, len(_PAGE_SPECS))
            for page_number, page in enumerate(document, start=1):
                with self.subTest(orientation=orientation, page=page_number):
                    self.assertEqual(page.rotation, 0)
                    self.assertAlmostEqual(page.rect.width, target_width, delta=0.1)
                    self.assertAlmostEqual(page.rect.height, target_height, delta=0.1)
                    text = page.get_text("text", sort=False)
                    page_mark_order = [
                        f"P{page_number:02d}-{corner}" for corner in _CORNERS
                    ]
                    positions = [text.find(mark) for mark in page_mark_order]
                    self.assertTrue(all(position >= 0 for position in positions), text)
                    self.assertEqual(positions, sorted(positions), text)
                    actual_mark_order.extend(page_mark_order)

            self.assertEqual(actual_mark_order, expected_mark_order)


class A4PrintCopyCoreTest(A4PrintCopyAssertions, unittest.TestCase):
    def setUp(self):
        self.source = _make_pdf_with_corner_marks()

    def assert_rotation_geometry_matches_source(self, result: bytes, orientation: str):
        target_width, target_height = (
            (_A4_WIDTH, _A4_HEIGHT)
            if orientation == "portrait"
            else (_A4_HEIGHT, _A4_WIDTH)
        )

        with (
            pymupdf.open(stream=self.source, filetype="pdf") as source_document,
            pymupdf.open(stream=result, filetype="pdf") as result_document,
        ):
            for source_page, result_page in zip(
                source_document, result_document, strict=True
            ):
                source_width = source_page.rect.width
                source_height = source_page.rect.height
                scale = min(target_width / source_width, target_height / source_height)
                offset_x = (target_width - source_width * scale) / 2
                offset_y = (target_height - source_height * scale) / 2

                for corner in _CORNERS:
                    mark = f"P{source_page.number + 1:02d}-{corner}"
                    source_rect = source_page.search_for(mark)[0]
                    visible_rect = source_rect * source_page.rotation_matrix
                    result_rect = result_page.search_for(mark)[0]
                    expected_x = offset_x + (visible_rect.x0 + visible_rect.x1) * scale / 2
                    expected_y = offset_y + (visible_rect.y0 + visible_rect.y1) * scale / 2
                    result_x = (result_rect.x0 + result_rect.x1) / 2
                    result_y = (result_rect.y0 + result_rect.y1) / 2
                    with self.subTest(page=source_page.number + 1, mark=mark):
                        self.assertAlmostEqual(result_x, expected_x, delta=3)
                        self.assertAlmostEqual(result_y, expected_y, delta=3)

    def test_fit_pages_to_a4_bytes_supports_both_orientations_and_normalizes_rotation(self):
        source_digest = hashlib.sha256(self.source).digest()

        for orientation in ("portrait", "landscape"):
            with self.subTest(orientation=orientation):
                result = fit_pages_to_a4_bytes(self.source, orientation)

                self.assert_fitted_pdf(result, orientation)
                self.assert_rotation_geometry_matches_source(result, orientation)
                self.assertEqual(hashlib.sha256(self.source).digest(), source_digest)


class A4PrintCopyWebTest(A4PrintCopyAssertions, unittest.TestCase):
    def setUp(self):
        app = create_app()
        app.config.update(TESTING=True)
        self.client = app.test_client()
        self.source = _make_pdf_with_corner_marks()
        self.source_digest = hashlib.sha256(self.source).digest()

    def post(self, orientation: str | None, source: bytes | None = None):
        values = {}
        if orientation is not None:
            values["orientation"] = orientation
        if source is not None:
            values["file"] = (BytesIO(source), "source.pdf")
        return self.client.post(
            "/api/a4/download",
            data=values,
            content_type="multipart/form-data",
        )

    def assert_chinese_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIsInstance(response.json.get("error"), str)
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")

    def test_download_returns_fitted_pdf_for_both_orientations(self):
        for orientation in ("portrait", "landscape"):
            with self.subTest(orientation=orientation):
                response = self.post(orientation, self.source)

                self.assertEqual(response.status_code, 200, response.get_json(silent=True))
                self.assertEqual(response.mimetype, "application/pdf")
                self.assertIn("attachment", response.headers["Content-Disposition"])
                self.assert_fitted_pdf(response.data, orientation)
                self.assertEqual(hashlib.sha256(self.source).digest(), self.source_digest)

    def test_download_rejects_missing_parameters_invalid_orientation_and_invalid_pdfs(self):
        encrypted = _make_encrypted_pdf(self.source)
        requests = (
            (None, None),
            ("portrait", None),
            ("", self.source),
            ("diagonal", self.source),
            ("portrait", b"not a PDF"),
            ("portrait", encrypted),
        )
        for orientation, source in requests:
            with self.subTest(orientation=orientation, source_length=len(source or b"")):
                self.assert_chinese_error(self.post(orientation, source))


if __name__ == "__main__":
    unittest.main()
