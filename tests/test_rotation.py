"""Regression tests for selected-page PDF rotation."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

import pymupdf
from pypdf import PdfReader

from pdfquay.core import rotate_pdf


def create_pdf_bytes(rotations: list[int]) -> bytes:
    document = pymupdf.open()
    for index, rotation in enumerate(rotations, start=1):
        page = document.new_page()
        page.insert_text((72, 72), f"PAGE-{index}")
        page.set_rotation(rotation)
    content = document.tobytes()
    document.close()
    return content


class RotationTest(unittest.TestCase):
    def test_selected_pages_accumulate_rotation_and_preserve_other_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            source.write_bytes(create_pdf_bytes([90, 270, 180, 0]))
            source_hash = hashlib.sha256(source.read_bytes()).digest()

            for angle, expected_rotations in (
                (90, [180, 0, 180, 0]),
                (180, [270, 90, 180, 0]),
                (270, [0, 180, 180, 0]),
            ):
                output = Path(directory) / f"rotated-{angle}.pdf"
                with self.subTest(angle=angle):
                    rotate_pdf(source, output, [0, 1], angle)

                    result = PdfReader(str(output))
                    self.assertEqual(
                        [page.rotation % 360 for page in result.pages],
                        expected_rotations,
                    )
                    self.assertEqual(
                        [page.extract_text().strip() for page in result.pages],
                        ["PAGE-1", "PAGE-2", "PAGE-3", "PAGE-4"],
                    )
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), source_hash)

    def test_rejects_page_indexes_outside_both_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            source.write_bytes(create_pdf_bytes([0, 90, 180]))

            for index in (-1, 3):
                output = Path(directory) / f"invalid-{index}.pdf"
                with self.subTest(index=index), self.assertRaisesRegex(
                    ValueError, "超出 PDF 页数范围"
                ):
                    rotate_pdf(source, output, [index], 90)
                self.assertFalse(output.exists())

    def test_rejects_duplicate_page_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            output = Path(directory) / "rotated.pdf"
            source.write_bytes(create_pdf_bytes([0, 90, 180]))

            with self.assertRaisesRegex(ValueError, "不能重复指定"):
                rotate_pdf(source, output, [1, 1], 90)

            self.assertFalse(output.exists())

    def test_rejects_unsupported_angles(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            source.write_bytes(create_pdf_bytes([0, 90, 180]))

            for angle in (0, 45, 360):
                output = Path(directory) / f"invalid-angle-{angle}.pdf"
                with self.subTest(angle=angle), self.assertRaisesRegex(
                    ValueError, "仅支持 90、180 或 270 度"
                ):
                    rotate_pdf(source, output, [0], angle)
                self.assertFalse(output.exists())


@unittest.skipUnless(importlib.util.find_spec("flask"), "Flask is not installed")
class RotationApiTest(unittest.TestCase):
    def setUp(self):
        from pdfquay.web import create_app

        self.client = create_app().test_client()
        self.pdf_bytes = create_pdf_bytes([90, 270, 0])

    def post_rotation(self, pages: str, angle: str):
        return self.client.post(
            "/api/rotate",
            data={
                "pages": pages,
                "angle": angle,
                "file": (io.BytesIO(self.pdf_bytes), "source.pdf"),
            },
            content_type="multipart/form-data",
        )

    def test_invalid_rotation_inputs_return_chinese_errors(self):
        invalid_angle = self.post_rotation("1", "45")
        self.assertEqual(invalid_angle.status_code, 400)
        self.assertEqual(
            invalid_angle.json["error"], "旋转角度仅支持 90、180 或 270 度。"
        )

        out_of_range_page = self.post_rotation("4", "90")
        self.assertEqual(out_of_range_page.status_code, 400)
        self.assertEqual(
            out_of_range_page.json["error"], "页码 4 超出 PDF 的总页数 3。"
        )

    def test_successful_rotation_uses_chinese_download_name(self):
        response = self.post_rotation("1,3", "90")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        content_disposition = response.headers["Content-Disposition"]
        encoded_name = content_disposition.split("filename*=UTF-8''", 1)[1]
        self.assertEqual(unquote(encoded_name), "已旋转_source.pdf")


if __name__ == "__main__":
    unittest.main()
