"""通过真实浏览器验证 PDF 文件与页面重排。"""

from __future__ import annotations

import hashlib
import os
import re
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pymupdf
from playwright.sync_api import Page, Response, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
BROWSER_PATH = Path("/root/.cache/ms-playwright")
SOURCES = (("A", "source-a.pdf"), ("B", "source-b.pdf"))
EXPECTED_PAGES = [("B", 1), ("A", 1), ("B", 2), ("A", 2)]


def create_pdf(path: Path, marker: str) -> None:
    """Create a two-page PDF with a distinct marker on each page."""
    with pymupdf.open() as document:
        for page_number in (1, 2):
            page = document.new_page()
            page.insert_text(
                (72, 72),
                f"PDFQUAY-MERGE-REORDER-{marker}-{page_number}",
                fontsize=18,
            )
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read the address printed by the local development server."""
    if process.stdout is None:
        raise AssertionError("服务进程没有可读取的输出")

    deadline = time.monotonic() + 20
    output = ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.25)
        if ready:
            output += os.read(process.stdout.fileno(), 4096).decode(errors="replace")
            match = re.search(r"http://127\.0\.0\.1:(\d+)", output)
            if match:
                return match.group(0)
        if process.poll() is not None:
            break
    raise AssertionError(
        "本机服务未能报告监听地址 "
        f"(退出状态：{process.poll()}): {output}"
    )


def page_markers(pdf_path: Path) -> list[tuple[str, int]]:
    """Extract the source and page marker from every downloaded page."""
    reader = PdfReader(pdf_path)
    markers: list[tuple[str, int]] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-MERGE-REORDER-([AB])-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append((matches[0][0], int(matches[0][1])))
    return markers


def stop_server(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if process.stdout is not None:
        process.stdout.close()


def expected_page_rows(page: Page) -> bool:
    return page.evaluate(
        """() => {
          const rows = [...document.querySelectorAll('#merge-pages .merge-page-row')];
          const expectedFiles = ['source-b.pdf', 'source-a.pdf', 'source-b.pdf', 'source-a.pdf'];
          const expectedLabels = [
            '输出第 1 页 · 原第 1 页',
            '输出第 2 页 · 原第 1 页',
            '输出第 3 页 · 原第 2 页',
            '输出第 4 页 · 原第 2 页',
          ];
          return rows.length === expectedFiles.length && rows.every((row, index) =>
            row.querySelector('.merge-page-copy small')?.textContent === expectedFiles[index]
            && row.querySelector('.merge-page-copy strong')?.textContent === expectedLabels[index]
          );
        }"""
    )


def run_browser_flow(url: str, source_paths: dict[str, Path], download_path: Path) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    server_errors: list[str] = []
    preview_responses: list[Response] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.set_default_timeout(15_000)
            page.on(
                "console",
                lambda message: console_errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            def record_response(response: Response) -> None:
                if response.status >= 500:
                    server_errors.append(f"{response.status} {response.url}")
                if "/api/merge/preview" in response.url:
                    preview_responses.append(response)

            page.on("response", record_response)
            page.goto(url, wait_until="networkidle")
            page.locator(".tool-tab[data-tool='merge']").click()
            page.wait_for_function(
                """() => document.querySelector('#file-input')?.multiple === true"""
            )
            page.locator("#file-input").set_input_files(
                [str(source_paths[marker]) for marker, _filename in SOURCES]
            )

            page.wait_for_function(
                """() => document.querySelectorAll('#merge-files .merge-file-row').length === 2
                  && document.querySelector('#merge-summary')?.textContent.includes('输出 4 页')"""
            )
            assert not page.locator("#download-merged").is_disabled(), "合并下载按钮未启用"

            first_file = page.locator("#merge-files .merge-file-row").nth(0)
            first_file.locator("button[data-merge-action='down']").click()
            page.wait_for_function(
                """() => {
                  const rows = [...document.querySelectorAll('#merge-files .merge-file-row')];
                  return rows.length === 2
                    && rows[0].querySelector('.merge-file-copy strong')?.textContent === 'source-b.pdf'
                    && rows[1].querySelector('.merge-file-copy strong')?.textContent === 'source-a.pdf'
                    && document.querySelector('#merge-summary')?.textContent.includes('输出 4 页');
                }"""
            )

            page.locator(
                "#merge-pages li[data-merge-page-index='2'] "
                "button[data-merge-page-action='up']"
            ).click()
            page.wait_for_function(
                """() => {
                  const rows = [...document.querySelectorAll('#merge-pages .merge-page-row')];
                  const expectedFiles = ['source-b.pdf', 'source-a.pdf', 'source-b.pdf', 'source-a.pdf'];
                  const expectedLabels = [
                    '输出第 1 页 · 原第 1 页',
                    '输出第 2 页 · 原第 1 页',
                    '输出第 3 页 · 原第 2 页',
                    '输出第 4 页 · 原第 2 页',
                  ];
                  return rows.length === expectedFiles.length && rows.every((row, index) =>
                    row.querySelector('.merge-page-copy small')?.textContent === expectedFiles[index]
                    && row.querySelector('.merge-page-copy strong')?.textContent === expectedLabels[index]
                  );
                }"""
            )
            assert expected_page_rows(page), "页面 UI 顺序与预期不符"

            page.locator(
                "#merge-pages li[data-merge-page-index='3'] "
                "button[data-merge-page-action='select']"
            ).click()
            page.wait_for_function(
                """() => document.querySelector('#page-label')?.textContent.includes('输出第 4 页')
                  && (() => {
                    const image = document.querySelector('#page-wrap img.preview-image');
                    return image && image.complete && image.naturalWidth > 0 && image.naturalHeight > 0;
                  })()"""
            )
            assert preview_responses, "选择输出第 4 页后没有调用合并预览接口"
            preview = preview_responses[-1]
            assert preview.status == 200, (preview.status, preview.url)
            assert preview.headers.get("content-type", "").startswith("image/png")
            assert preview.headers.get("x-page") == "4", preview.headers
            assert preview.body().startswith(b"\x89PNG\r\n\x1a\n"), "预览响应不是 PNG"

            with page.expect_download(timeout=15_000) as download_info:
                page.locator("#download-merged").click()
            download_info.value.save_as(str(download_path))
            page.locator("#status").wait_for(state="attached")
            assert page.locator("#status").inner_text().startswith("已下载合并后的 PDF")
            context.close()
        finally:
            browser.close()

    assert not console_errors, f"浏览器 console.error: {console_errors}"
    assert not page_errors, f"浏览器 pageerror: {page_errors}"
    assert not server_errors, f"浏览器收到 HTTP 5xx: {server_errors}"


def main() -> None:
    if not BROWSER_PATH.is_dir():
        raise AssertionError(f"找不到预装的 Playwright 浏览器目录：{BROWSER_PATH}")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSER_PATH)

    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-merge-reorder-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()

        source_paths = {marker: root / filename for marker, filename in SOURCES}
        source_hashes: dict[str, bytes] = {}
        for marker, path in source_paths.items():
            create_pdf(path, marker)
            source_hashes[marker] = hashlib.sha256(path.read_bytes()).digest()

        download_path = root / "merged.pdf"
        environment["TMPDIR"] = str(server_temporary)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            run_browser_flow(url, source_paths, download_path)
        finally:
            stop_server(process)

        assert page_markers(download_path) == EXPECTED_PAGES
        for marker, path in source_paths.items():
            assert hashlib.sha256(path.read_bytes()).digest() == source_hashes[marker]
        assert not any(server_temporary.iterdir()), "服务遗留了临时文件"

    print("PDFQuay 文件与页面顺序 Playwright 浏览器冒烟测试通过")


if __name__ == "__main__":
    main()
