#!/usr/bin/env python3
"""通过正式网页和真实 Chromium 验证章节书签拆分与 ZIP 内容。"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

import pymupdf
from pypdf import PdfReader
from playwright.sync_api import sync_playwright

from smoke_bookmark_chapter_split import (
    CLI,
    DOWNLOAD_BUTTON,
    FILE_INPUT,
    ROOT,
    Service,
    assert_error_case,
    browser_launch_options,
    evidence_directory,
    parse_ui_items,
    select_bookmark_mode,
    short_playwright_tmpdir,
    wait_for_preview_response,
    wait_for_status,
)


EXPECTED_ITEMS = [
    ("前置内容", 1, 2, 2),
    ("第一章 绪论", 3, 6, 4),
    ("第二章 方法", 7, 8, 2),
    ("第三章 结论", 9, 12, 4),
]
EXPECTED_DOWNLOAD_NAMES = ["01_前置内容.pdf", "02_第二章 方法.pdf"]
EXPECTED_PAGE_GROUPS = [[1, 2], [7, 8]]
BOOKMARK_ITEMS = "#bookmark-split-items"
BOOKMARK_STATUS = "#bookmark-split-status"


def create_no_bookmark_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, 4):
            page = document.new_page()
            page.insert_text((54, 72), f"PDFQUAY-NO-BOOKMARK-PAGE-{page_number:02d}")
        document.save(path)


def inspect_pdf(pdf_bytes: bytes, expected_pages: list[int]) -> None:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == len(expected_pages), (len(reader.pages), expected_pages)
    actual_pages: list[int] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        markers = [
            line
            for line in text.splitlines()
            if line.startswith("PDFQUAY-BOOKMARK-CHAPTER-PAGE-")
        ]
        assert len(markers) == 1, (text, markers)
        actual_pages.append(int(markers[0].rsplit("-", 1)[1]))
    assert actual_pages == expected_pages, (actual_pages, expected_pages)


def inspect_archive(archive_path: Path, evidence: Path) -> list[str]:
    extracted = evidence / "extracted"
    extracted.mkdir()
    results: list[str] = []
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert names == EXPECTED_DOWNLOAD_NAMES, names
        assert len(names) == len(set(names)), names
        for name, expected_pages in zip(names, EXPECTED_PAGE_GROUPS, strict=True):
            pdf_bytes = archive.read(name)
            inspect_pdf(pdf_bytes, expected_pages)
            extracted_path = extracted / name
            extracted_path.write_bytes(pdf_bytes)
            inspect_pdf(extracted_path.read_bytes(), expected_pages)
            results.append(f"{name}: 物理页 {expected_pages}")
    all_exported_pages = [page for group in EXPECTED_PAGE_GROUPS for page in group]
    assert all_exported_pages == [1, 2, 7, 8]
    assert not set(range(3, 7)).intersection(all_exported_pages)
    assert not set(range(9, 13)).intersection(all_exported_pages)
    return results


def run_browser_flow(url: str, source: Path, no_bookmarks: Path, evidence: Path) -> Path:
    archive_path = evidence / "已选择章节.zip"
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []
    expected_preview_errors: list[str] = []
    with short_playwright_tmpdir(), sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        def record_response(response) -> None:
            if response.status == 400 and response.url.endswith(
                "/api/split/bookmarks/preview"
            ):
                expected_preview_errors.append(response.url)
            elif response.status >= 400:
                http_errors.append(f"HTTP {response.status}: {response.url}")

        page.on("response", record_response)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            select_bookmark_mode(page)
            response, payload = wait_for_preview_response(page, source)
            assert response.status == 200, payload
            assert payload.get("page_count") == 12, payload
            api_items = [
                (
                    item["title"],
                    item["start_page"],
                    item["end_page"],
                    item["page_count"],
                )
                for item in payload["items"]
            ]
            assert api_items == EXPECTED_ITEMS, api_items
            (evidence / "章节预览.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            assert "4 个可拆分章节" in wait_for_status(page), page.locator(
                BOOKMARK_STATUS
            ).inner_text()
            assert parse_ui_items(page) == EXPECTED_ITEMS
            checkboxes = page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]")
            assert checkboxes.count() == 4
            assert page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]:checked").count() == 4

            checkboxes.nth(1).uncheck()
            checkboxes.nth(3).uncheck()
            selected_count = page.locator(
                f"{BOOKMARK_ITEMS} input[type=checkbox]:checked"
            ).count()
            assert selected_count == 2
            assert "已选择 2 个" in page.locator(BOOKMARK_STATUS).inner_text()
            page.screenshot(path=str(evidence / "章节选择.png"), full_page=True)

            download_button = page.locator(DOWNLOAD_BUTTON)
            assert download_button.is_enabled()
            with page.expect_download(timeout=30_000) as download_event:
                download_button.click()
            download = download_event.value
            assert download.suggested_filename == "已拆分章节_bookmark_chapters_sample.zip"
            download.save_as(archive_path)
            assert archive_path.is_file() and archive_path.stat().st_size > 0

            assert_error_case(
                page,
                no_bookmarks,
                evidence,
                "无书签提示.png",
                "没有一级书签",
                "请切换到“手动输入范围”按页码拆分。",
            )
        finally:
            context.close()
            browser.close()

    expected_resource_errors = [
        message
        for message in console_errors
        if re.search(
            r"Failed to load resource: the server responded with a status of 400(?: \([^)]*\))?",
            message,
            re.IGNORECASE,
        )
    ]
    unexpected_console_errors = [
        message for message in console_errors if message not in expected_resource_errors
    ]
    if len(expected_preview_errors) != 1:
        http_errors.append(
            "预期收到 1 次无书签预览 HTTP 400，实际收到 "
            f"{len(expected_preview_errors)} 次：{expected_preview_errors}"
        )
    if len(expected_resource_errors) != len(expected_preview_errors):
        http_errors.append(
            "无书签 HTTP 400 对应的浏览器资源错误数量不匹配："
            f"{len(expected_resource_errors)} 条错误、"
            f"{len(expected_preview_errors)} 次响应"
        )
    diagnostics = [
        *(f"预期校验响应：HTTP 400 {url}" for url in expected_preview_errors),
        *(
            f"与预期校验响应对应的浏览器资源提示：{message}"
            for message in expected_resource_errors
        ),
        *(f"pageerror: {message}" for message in page_errors),
        *(f"console.error: {message}" for message in unexpected_console_errors),
        *http_errors,
    ]
    (evidence / "浏览器日志.txt").write_text(
        "\n".join(diagnostics) + ("\n" if diagnostics else "无浏览器错误。\n"),
        encoding="utf-8",
    )
    assert not unexpected_console_errors, unexpected_console_errors
    assert not page_errors, page_errors
    assert not http_errors, http_errors
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="启动本地 PDFQuay，并用真实浏览器验证章节书签拆分。"
    )
    parser.add_argument(
        "--launch",
        action="store_true",
        required=True,
        help="启动正式本地网页服务并执行 Chromium 上传、选择和下载流程",
    )
    arguments = parser.parse_args()
    if not arguments.launch:
        parser.error("必须使用 --launch 启动正式应用并运行浏览器验证。")

    evidence = evidence_directory()
    source = evidence / "bookmark_chapters_sample.pdf"
    no_bookmarks = evidence / "无书签样例.pdf"
    generator = ROOT / "examples" / "bookmark_chapters" / "generate_sample.py"
    subprocess.run(
        [sys.executable, str(generator), str(source)],
        cwd=ROOT,
        check=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    create_no_bookmark_pdf(no_bookmarks)
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (source, no_bookmarks)
    }

    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="pdfquay-bookmark-chapters-") as temporary:
        server_temporary = Path(temporary) / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        service = Service(process)
        try:
            url = service.wait_url()
            archive_path = run_browser_flow(url, source, no_bookmarks, evidence)
            archive_results = inspect_archive(archive_path, evidence)
        finally:
            service.stop()
            (evidence / "服务日志.txt").write_text(
                "".join(service.lines), encoding="utf-8"
            )

        assert not list(server_temporary.iterdir()), list(server_temporary.iterdir())

    current_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (source, no_bookmarks)
    }
    assert current_hashes == source_hashes, (source_hashes, current_hashes)
    report = (
        "PDFQuay 按书签拆分真实浏览器冒烟检查：通过\n"
        "正式本地网页上传、一级章节预览、勾选与 ZIP 下载：通过\n"
        "前置内容、嵌套书签归属、未选章节不导出：通过\n"
        "无书签中文引导提示：通过\n"
        "ZIP 解压后使用 pypdf 核对页数、页标识与页序：\n"
        + "\n".join(archive_results)
        + "\n源文件 SHA-256：\n"
        + "\n".join(f"{name}: {digest}" for name, digest in source_hashes.items())
        + "\n"
    )
    (evidence / "核验结果.txt").write_text(report, encoding="utf-8")
    print("PDFQuay 按书签拆分真实浏览器冒烟检查通过")
    print("已核验前置内容、嵌套书签、未选章节和无书签提示")
    print(f"ZIP：{archive_path}")
    print(f"截图、解压 PDF 与日志：{evidence}")


if __name__ == "__main__":
    main()
