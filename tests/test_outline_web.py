from __future__ import annotations

from io import BytesIO
import json
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.web import create_app


def _make_pdf() -> bytes:
    document = pymupdf.open()
    for number in range(1, 4):
        page = document.new_page()
        page.insert_text((72, 72), f"PAGE-{number}")
    document[1].set_rotation(90)
    document.set_toc([[1, "既有章节", 1], [2, "既有小节", 2]])
    result = document.tobytes()
    document.close()
    return result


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


class OutlineWebTest(unittest.TestCase):
    def setUp(self):
        app = create_app()
        app.config.update(TESTING=True)
        self.client = app.test_client()
        self.source = _make_pdf()

    def _post_download(self, outline: list[dict]):
        return self.client.post(
            "/api/outline/download",
            data={
                "file": (BytesIO(self.source), "sample.pdf"),
                "outline": json.dumps(outline, ensure_ascii=False),
            },
            content_type="multipart/form-data",
        )

    def test_outline_api_reads_existing_two_level_bookmarks(self):
        response = self.client.post(
            "/api/outline",
            data={"file": (BytesIO(self.source), "sample.pdf")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {
                "outline": [
                    {
                        "title": "既有章节",
                        "page": 1,
                        "children": [
                            {"title": "既有小节", "page": 2, "children": []}
                        ],
                    }
                ]
            },
        )

    def test_download_preserves_submitted_outline_pages_and_rotation(self):
        submitted_outline = [
            {
                "title": "既有章节",
                "page": 1,
                "children": [{"title": "既有小节", "page": 2}],
            },
            {"title": "新章节", "page": 3, "children": []},
        ]

        response = self._post_download(submitted_outline)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        reader = PdfReader(BytesIO(response.data))
        self.assertEqual(len(reader.pages), 3)
        self.assertEqual(
            [page.extract_text().strip() for page in reader.pages],
            ["PAGE-1", "PAGE-2", "PAGE-3"],
        )
        self.assertEqual([page.rotation for page in reader.pages], [0, 90, 0])
        self.assertEqual(
            _outline_entries(reader),
            [
                ("既有章节", 1, 1),
                ("既有小节", 2, 2),
                ("新章节", 1, 3),
            ],
        )

    def test_download_rejects_invalid_outlines_with_chinese_errors(self):
        invalid_outlines = [
            (
                [{"title": "  ", "page": 1, "children": []}],
                "标题不能为空",
            ),
            (
                [{"title": "超范围", "page": 4, "children": []}],
                "目标页须在 1 到 3 之间",
            ),
            ([], "书签"),
        ]

        for outline, expected_error in invalid_outlines:
            with self.subTest(outline=outline):
                response = self._post_download(outline)

                self.assertEqual(response.status_code, 400)
                payload = response.get_json()
                self.assertIsInstance(payload, dict)
                self.assertIn(expected_error, payload["error"])


if __name__ == "__main__":
    unittest.main()
