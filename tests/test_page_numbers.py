"""页码功能少量真实 PDF 冒烟测试。"""
import io
import os
import subprocess
import sys
import tempfile
import unittest

import pymupdf
from pypdf import PdfWriter

from pdfquay.web import create_app
from pdfquay.page_numbers import NumberingOptions, number_pages, preview_page


class PageNumbersSmokeTest(unittest.TestCase):
    def setUp(self):
        doc = pymupdf.open()
        self.labels = ["cover", "portrait", "landscape", "rotated", "cropped"]
        for label, width, height in zip(self.labels, (595, 595, 842, 595, 595), (842, 842, 595, 842, 842)):
            page = doc.new_page(width=width, height=height)
            page.insert_text((72, 100), label)
        doc[3].set_rotation(90)
        doc[4].set_cropbox(pymupdf.Rect(30, 40, 560, 800))
        doc[4].set_rotation(270)
        self.source = doc.tobytes()
        self.original = pymupdf.open(stream=self.source, filetype="pdf")
        doc.close()

    def tearDown(self):
        self.original.close()

    def assert_chinese_error(self, response, expected_message):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIsInstance(response.json, dict)
        self.assertRegex(response.json["error"], r"[\u4e00-\u9fff]")
        self.assertIn(expected_message, response.json["error"])

    @staticmethod
    def _span(page, expected):
        compact = expected.replace(" ", "")
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    if "".join(span["text"].split()) == compact:
                        return span
        raise AssertionError(f"找不到页码 {expected!r}: {page.get_text()!r}")

    def test_numbering_preserves_mixed_page_geometry_and_content(self):
        opts = NumberingOptions(position="center", number_format="fraction", start=7, skip=1)
        output = number_pages(self.source, opts)
        result = pymupdf.open(stream=output, filetype="pdf")
        self.assertEqual(result.page_count, len(self.labels))
        for index, (before, after) in enumerate(zip(self.original, result)):
            self.assertEqual(after.rotation, before.rotation)
            self.assertEqual(tuple(after.rect), tuple(before.rect))
            self.assertEqual(tuple(after.mediabox), tuple(before.mediabox))
            self.assertEqual(tuple(after.cropbox), tuple(before.cropbox))
            self.assertIn(self.labels[index], after.get_text())
            if index == 0:
                self.assertNotIn("7/5", after.get_text().replace(" ", ""))
            else:
                expected = f"{index + 6}/5"
                span = self._span(after, expected)
                visible_box = pymupdf.Rect(span["bbox"]) * after.rotation_matrix
                self.assertGreater(visible_box.y0, after.rect.height * 0.70)
                self.assertAlmostEqual(visible_box.x0 + visible_box.x1, after.rect.width, delta=after.rect.width * 0.14)
        result.close()

    def test_three_footer_positions_render_in_their_visual_regions(self):
        for position in ("left", "center", "right"):
            output = number_pages(self.source, NumberingOptions(position=position))
            doc = pymupdf.open(stream=output, filetype="pdf")
            page = doc[1]
            box = pymupdf.Rect(self._span(page, "2")["bbox"]) * page.rotation_matrix
            center = (box.x0 + box.x1) / 2
            if position == "left":
                self.assertLess(box.x0 / page.rect.width, 0.1)
            elif position == "center":
                self.assertAlmostEqual(center / page.rect.width, 0.5, delta=0.05)
            else:
                self.assertGreater(box.x1 / page.rect.width, 0.9)
            self.assertGreater(box.y0, page.rect.height * 0.70)
            png = preview_page(self.source, NumberingOptions(position=position), page_index=1)
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            doc.close()

    def test_web_preview_and_download_process_uploaded_pdf(self):
        client = create_app().test_client()
        options = {"position": "right", "format": "fraction", "start": "7", "skip": "1"}
        info = client.post(
            "/api/info", data={"file": (io.BytesIO(self.source), "mixed.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.json["pages"], len(self.labels))
        preview = client.post(
            "/api/preview", data={
                **options, "page": "1", "file": (io.BytesIO(self.source), "mixed.pdf"),
            }, content_type="multipart/form-data",
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.mimetype, "image/png")
        self.assertTrue(preview.data.startswith(b"\x89PNG\r\n\x1a\n"))
        download = client.post(
            "/api/number-pages", data={
                **options, "file": (io.BytesIO(self.source), "mixed.pdf"),
            }, content_type="multipart/form-data",
        )
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.mimetype, "application/pdf")
        result = pymupdf.open(stream=download.data, filetype="pdf")
        self.assertEqual(result.page_count, len(self.labels))
        self.assertIn("8/5", result[2].get_text().replace(" ", ""))
        result.close()

    def test_web_number_pages_rejects_empty_pdf_with_chinese_error(self):
        empty_pdf = io.BytesIO()
        PdfWriter().write(empty_pdf)
        invalid_pdfs = (
            (b"", "empty-upload.pdf", "无法读取 PDF"),
            (empty_pdf.getvalue(), "zero-page.pdf", "PDF 中没有可编号的页面"),
        )
        client = create_app().test_client()
        for source, filename, expected_message in invalid_pdfs:
            with self.subTest(filename=filename):
                response = client.post(
                    "/api/number-pages",
                    data={"file": (io.BytesIO(source), filename)},
                    content_type="multipart/form-data",
                )
                self.assert_chinese_error(response, expected_message)

    def test_web_number_pages_rejects_invalid_options_with_chinese_errors(self):
        invalid_options = (
            ({"position": "top"}, "页码位置必须为"),
            ({"format": "roman"}, "页码格式必须为"),
            ({"start": "invalid"}, "起始编号和跳过页数须为整数"),
            ({"start": "-1"}, "起始编号必须是大于或等于 0 的整数"),
            ({"skip": "-1"}, "跳过的封面页数必须是大于或等于 0 的整数"),
            ({"skip": "6"}, "跳过的封面页数不能超过 PDF 总页数"),
        )
        client = create_app().test_client()
        for options, expected_message in invalid_options:
            with self.subTest(options=options):
                response = client.post(
                    "/api/number-pages",
                    data={
                        **options,
                        "file": (io.BytesIO(self.source), "mixed.pdf"),
                    },
                    content_type="multipart/form-data",
                )
                self.assert_chinese_error(response, expected_message)

    def test_cli_outputs_new_file_and_rejects_overwriting_source(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            source_path = os.path.join(tmp, "mixed.pdf")
            output_path = os.path.join(tmp, "numbered.pdf")
            with open(source_path, "wb") as stream:
                stream.write(self.source)
            result = subprocess.run(
                [sys.executable, "-m", "pdfquay", "number-pages", source_path, "-o", output_path,
                 "--position", "right", "--format", "fraction", "--start", "7", "--skip", "1"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.path.exists(output_path))
            with open(source_path, "rb") as stream:
                self.assertEqual(stream.read(), self.source)
            result_doc = pymupdf.open(output_path)
            self.assertIn("7/5", result_doc[1].get_text().replace(" ", ""))
            result_doc.close()
            same_path = subprocess.run(
                [sys.executable, "-m", "pdfquay", "number-pages", source_path, "-o", source_path],
                text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(same_path.returncode, 0)
            with open(source_path, "rb") as stream:
                self.assertEqual(stream.read(), self.source)


if __name__ == "__main__":
    unittest.main()
