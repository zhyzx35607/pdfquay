from __future__ import annotations

from io import BytesIO
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.outline_editor import read_outline, write_outline


def _outline_entries(reader: PdfReader) -> list[tuple[str, int, int]]:
    entries: list[tuple[str, int, int]] = []

    def walk(items, level: int = 1) -> None:
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
            else:
                entries.append(
                    (item.title, level, reader.get_destination_page_number(item) + 1)
                )

    walk(reader.outline)
    return entries


class OutlineEditorSmokeTest(unittest.TestCase):
    def test_read_and_write_two_level_outline_preserves_original_pages(self):
        document = pymupdf.open()
        page_texts = [f"PAGE-{number}" for number in range(1, 7)]
        for text in page_texts:
            page = document.new_page()
            page.insert_text((72, 72), text)
        document.set_toc([[1, "旧目录", 2], [2, "旧小节", 3], [1, "附录", 5]])
        source = document.tobytes()
        document.close()
        original_source = source

        self.assertEqual(read_outline(source), [
            {"title": "旧目录", "page": 2, "level": 1},
            {"title": "旧小节", "page": 3, "level": 2},
            {"title": "附录", "page": 5, "level": 1},
        ])

        edited_outline = [
            {"title": "第一章 绪论", "page": 1, "level": 1},
            {"title": "1.1 背景", "page": 2, "level": 2},
            {"title": "第二章 方法", "page": 4, "level": 1},
            {"title": "2.1 实验", "page": 6, "level": 2},
        ]
        result = write_outline(source, edited_outline)

        self.assertEqual(source, original_source)
        self.assertEqual(len(PdfReader(BytesIO(result)).pages), 6)
        reader = PdfReader(BytesIO(result))
        self.assertEqual(
            [page.extract_text().strip() for page in reader.pages], page_texts
        )
        self.assertEqual(_outline_entries(reader), [
            ("第一章 绪论", 1, 1),
            ("1.1 背景", 2, 2),
            ("第二章 方法", 1, 4),
            ("2.1 实验", 2, 6),
        ])
