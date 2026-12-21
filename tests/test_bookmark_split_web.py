from __future__ import annotations

from io import BytesIO
import re
import unittest
import zipfile

import pymupdf
from pypdf import PdfReader
from werkzeug.datastructures import MultiDict

from pdfquay.web import create_app


def _make_pdf_with_toc(toc: list[list[object]], *, page_count: int = 7) -> bytes:
    with pymupdf.open() as document:
        for number in range(1, page_count + 1):
            page = document.new_page()
            page.insert_text((72, 72), f"PAGE-{number}")
        if toc:
            document.set_toc(toc)
        output = BytesIO()
        document.save(output)
        return output.getvalue()


def _make_pdf(*, with_bookmarks: bool = True) -> bytes:
    toc = (
        [
            [1, "第一章", 2],
            [2, "第一章小节", 2],
            [1, "重复标题", 4],
            [1, "重复标题", 5],
            [1, "末章", 7],
        ]
        if with_bookmarks
        else []
    )
    return _make_pdf_with_toc(toc)


class BookmarkSplitWebTest(unittest.TestCase):
    def setUp(self):
        app = create_app()
        app.config.update(TESTING=True)
        self.client = app.test_client()
        self.source = _make_pdf()

    def _post_preview(self, source: bytes | None = None):
        return self.client.post(
            "/api/split/bookmarks/preview",
            data={
                "file": (
                    BytesIO(self.source if source is None else source),
                    "sample.pdf",
                )
            },
            content_type="multipart/form-data",
        )

    def _post_download(self, item_ids: list[object], source: bytes | None = None):
        multipart = MultiDict(
            [
                (
                    "file",
                    (
                        BytesIO(self.source if source is None else source),
                        "sample.pdf",
                    ),
                ),
                *[("item_ids", str(item_id)) for item_id in item_ids],
            ]
        )
        return self.client.post(
            "/api/split/bookmarks/download",
            data=multipart,
            content_type="multipart/form-data",
        )

    def assert_chinese_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertIsInstance(response.get_json(), dict)
        self.assertRegex(response.get_json()["error"], r"[\u4e00-\u9fff]")

    def test_preview_reports_preface_and_root_chapter_ranges(self):
        response = self._post_preview()

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        payload = response.get_json()
        self.assertEqual(payload["page_count"], 7)
        items = payload["items"]
        self.assertEqual(
            [item["title"] for item in items],
            ["前置内容", "第一章", "重复标题", "重复标题", "末章"],
        )
        self.assertTrue(
            all(
                set(item)
                == {"id", "title", "start_page", "end_page", "page_count"}
                for item in items
            )
        )
        self.assertEqual(len({item["id"] for item in items}), len(items))
        self.assertEqual(
            [
                (item["start_page"], item["end_page"], item["page_count"])
                for item in items
            ],
            [(1, 1, 1), (2, 3, 2), (4, 4, 1), (5, 6, 2), (7, 7, 1)],
        )

    def test_preview_merges_multiple_root_bookmarks_on_same_page(self):
        source = _make_pdf_with_toc(
            [[1, "第一章", 1], [1, "同页别名", 1]], page_count=3
        )

        response = self._post_preview(source)

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(
            response.get_json()["items"],
            [
                {
                    "id": "chapter-1",
                    "title": "第一章、同页别名",
                    "start_page": 1,
                    "end_page": 3,
                    "page_count": 3,
                }
            ],
        )

    def test_preview_rejects_reverse_root_bookmarks_with_distinct_message(self):
        with pymupdf.open() as document:
            document.new_page()
            document.new_page()
            document.set_toc([[1, "第一章", 2], [1, "第二章", 1]])
            output = BytesIO()
            document.save(output)

        response = self._post_preview(output.getvalue())

        self.assert_chinese_error(response)
        self.assertIn("不能倒序", response.get_json()["error"])
        self.assertNotIn("同一页", response.get_json()["error"])

    def test_download_returns_only_selected_chapters_with_unique_chinese_names(self):
        preview = self._post_preview()
        items = preview.get_json()["items"]
        selected_ids = [items[2]["id"], items[3]["id"]]

        response = self._post_download(selected_ids)

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        self.assertEqual(response.mimetype, "application/zip")
        with zipfile.ZipFile(BytesIO(response.data)) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), len(selected_ids))
            self.assertEqual(len(names), len(set(names)))
            self.assertTrue(all("重复标题" in name for name in names))
            self.assertTrue(all(re.search(r"[\u4e00-\u9fff]", name) for name in names))
            expected_pages_by_name = {
                "01_重复标题.pdf": ["PAGE-4"],
                "02_重复标题 (2).pdf": ["PAGE-5", "PAGE-6"],
            }
            self.assertEqual(set(names), set(expected_pages_by_name))
            for name, expected_pages in expected_pages_by_name.items():
                with self.subTest(name=name):
                    reader = PdfReader(BytesIO(archive.read(name)))
                    pages = [page.extract_text().strip() for page in reader.pages]
                    self.assertEqual(len(pages), len(expected_pages))
                    self.assertEqual(pages, expected_pages)

    def test_download_sanitizes_chinese_filenames_and_preserves_collisions(self):
        source = _make_pdf_with_toc(
            [
                [1, "章节/说\u200b明:测试", 2],
                [1, "目录/说明:测试", 4],
            ]
        )

        response = self._post_download(["chapter-1", "chapter-2"], source)

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        with zipfile.ZipFile(BytesIO(response.data)) as archive:
            names = archive.namelist()
            self.assertEqual(names, ["01_说明测试.pdf", "02_说明测试 (2).pdf"])
            self.assertEqual(len(names), len(set(names)))
            self.assertTrue(all(re.search(r"[\u4e00-\u9fff]", name) for name in names))
            self.assertTrue(
                all(not any(character in name for character in '/\\:*?"<>|') for name in names)
            )
            expected_pages_by_name = {
                "01_说明测试.pdf": ["PAGE-2", "PAGE-3"],
                "02_说明测试 (2).pdf": ["PAGE-4", "PAGE-5", "PAGE-6", "PAGE-7"],
            }
            for name, expected_pages in expected_pages_by_name.items():
                with self.subTest(name=name):
                    reader = PdfReader(BytesIO(archive.read(name)))
                    pages = [page.extract_text().strip() for page in reader.pages]
                    self.assertEqual(pages, expected_pages)

    def test_download_can_select_preface_and_last_chapter(self):
        items = self._post_preview().get_json()["items"]

        response = self._post_download([items[0]["id"], items[-1]["id"]])

        self.assertEqual(response.status_code, 200, response.get_json(silent=True))
        with zipfile.ZipFile(BytesIO(response.data)) as archive:
            outputs = {
                name: [page.extract_text().strip() for page in PdfReader(BytesIO(archive.read(name))).pages]
                for name in archive.namelist()
            }
        self.assertEqual(list(outputs.values()), [["PAGE-1"], ["PAGE-7"]])

    def test_preview_rejects_pdf_without_root_bookmarks(self):
        response = self._post_preview(_make_pdf(with_bookmarks=False))

        self.assert_chinese_error(response)

    def test_download_rejects_unknown_bookmark_target(self):
        response = self._post_download(["not-a-bookmark"])

        self.assert_chinese_error(response)


if __name__ == "__main__":
    unittest.main()
