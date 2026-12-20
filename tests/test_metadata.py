"""Focused tests for PDF metadata reads and updates."""

from __future__ import annotations

import unittest
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from pdfquay.core import edit_metadata_bytes, read_metadata_bytes


def create_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=400)
    writer.add_blank_page(width=500, height=600)
    writer.add_metadata(
        {
            "/Title": "Original title",
            "/Author": "Original author",
            "/Subject": "Original subject",
            "/Custom": "Preserved custom metadata",
        }
    )
    writer._info.get_object()[NameObject("/Trapped")] = NameObject("/False")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class MetadataTest(unittest.TestCase):
    def test_read_returns_slash_free_keys_and_values(self):
        metadata = read_metadata_bytes(create_pdf())

        self.assertEqual(metadata["Title"], "Original title")
        self.assertEqual(metadata["Trapped"], "False")
        self.assertEqual(metadata["Custom"], "Preserved custom metadata")
        self.assertNotIn("/Title", metadata)

    def test_edit_preserves_unselected_metadata_and_all_pages(self):
        source = create_pdf()
        result = edit_metadata_bytes(
            source,
            {"Title": "Updated title", "Trapped": "True"},
        )

        metadata = read_metadata_bytes(result)
        pages = PdfReader(BytesIO(result)).pages
        self.assertEqual(metadata["Title"], "Updated title")
        self.assertEqual(metadata["Author"], "Original author")
        self.assertEqual(metadata["Subject"], "Original subject")
        self.assertEqual(metadata["Custom"], "Preserved custom metadata")
        self.assertEqual(metadata["Trapped"], "True")
        self.assertEqual(len(pages), 2)
        self.assertEqual(
            [(float(page.mediabox.width), float(page.mediabox.height)) for page in pages],
            [(300.0, 400.0), (500.0, 600.0)],
        )

    def test_edit_accepts_slash_prefixed_info_keys(self):
        result = edit_metadata_bytes(create_pdf(), {"/Author": "Updated author"})

        self.assertEqual(read_metadata_bytes(result)["Author"], "Updated author")

    def test_edit_rejects_unsupported_keys_and_non_string_values(self):
        with self.assertRaisesRegex(ValueError, "不支持的元数据字段"):
            edit_metadata_bytes(create_pdf(), {"Custom": "not writable"})
        with self.assertRaisesRegex(ValueError, "元数据值必须是字符串"):
            edit_metadata_bytes(create_pdf(), {"Title": 123})  # type: ignore[dict-item]
        for value in ("", " \t\n"):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "元数据值不能为空"
            ):
                edit_metadata_bytes(create_pdf(), {"Title": value})
        with self.assertRaisesRegex(ValueError, "陷印状态必须为 True、False 或 Unknown"):
            edit_metadata_bytes(create_pdf(), {"Trapped": "sometimes"})

    def test_read_and_edit_reject_invalid_pdfs(self):
        with self.assertRaisesRegex(ValueError, "无法读取 PDF"):
            read_metadata_bytes(b"not a PDF")
        with self.assertRaisesRegex(ValueError, "无法读取 PDF"):
            edit_metadata_bytes(b"not a PDF", {"Title": "Updated"})


if __name__ == "__main__":
    unittest.main()
