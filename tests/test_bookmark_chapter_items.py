from __future__ import annotations

import unittest
from io import BytesIO

from pypdf import PdfReader, PdfWriter

from pdfquay.core import bookmark_chapter_items_bytes, split_pages_bytes


def _make_pdf(
    page_count: int,
    bookmarks: list[tuple[str, int | None, int | None]],
) -> bytes:
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=72, height=72)

    outline_items = []
    for title, page_index, parent_index in bookmarks:
        parent = outline_items[parent_index] if parent_index is not None else None
        outline_items.append(writer.add_outline_item(title, page_index, parent=parent))

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class BookmarkChapterItemsTest(unittest.TestCase):
    def test_returns_level_one_chapters_and_preface_ranges(self):
        source = _make_pdf(
            5,
            [
                ("第一章", 1, None),
                ("小节（忽略）", 0, 0),
                ("第二章", 3, None),
            ],
        )

        self.assertEqual(
            bookmark_chapter_items_bytes(source),
            [
                {
                    "id": "preface",
                    "title": "前置页",
                    "start_page": 1,
                    "end_page": 1,
                    "page_count": 1,
                    "page_indexes": [0],
                },
                {
                    "id": "chapter-1",
                    "title": "第一章",
                    "start_page": 2,
                    "end_page": 3,
                    "page_count": 2,
                    "page_indexes": [1, 2],
                },
                {
                    "id": "chapter-2",
                    "title": "第二章",
                    "start_page": 4,
                    "end_page": 5,
                    "page_count": 2,
                    "page_indexes": [3, 4],
                },
            ],
        )

    def test_rejects_pdf_without_level_one_bookmarks(self):
        with self.assertRaisesRegex(ValueError, "没有一级书签"):
            bookmark_chapter_items_bytes(_make_pdf(2, []))

    def test_rejects_unresolvable_and_out_of_range_targets(self):
        for page_index, expected in ((None, "无法解析"), (999, "无法解析或超出")):
            with self.subTest(page_index=page_index):
                source = _make_pdf(2, [("异常章节", page_index, None)])
                with self.assertRaisesRegex(ValueError, expected):
                    bookmark_chapter_items_bytes(source)

    def test_rejects_level_one_bookmarks_on_the_same_page(self):
        source = _make_pdf(3, [("第一章", 1, None), ("第二章", 1, None)])

        with self.assertRaisesRegex(ValueError, "同一物理页"):
            bookmark_chapter_items_bytes(source)

    def test_rejects_reverse_level_one_targets(self):
        source = _make_pdf(3, [("第一章", 2, None), ("第二章", 1, None)])

        with self.assertRaisesRegex(ValueError, "不能倒序"):
            bookmark_chapter_items_bytes(source)

    def test_reuses_page_indexes_with_existing_splitter(self):
        source = _make_pdf(3, [("第一章", 1, None)])
        items = bookmark_chapter_items_bytes(source)
        split_pages = [
            len(PdfReader(BytesIO(pdf_bytes)).pages)
            for pdf_bytes in split_pages_bytes(
                source, [item["page_indexes"] for item in items]
            )
        ]

        self.assertEqual(split_pages, [1, 2])


if __name__ == "__main__":
    unittest.main()
