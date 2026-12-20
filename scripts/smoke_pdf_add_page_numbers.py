"""Exercise PDF page numbering through the local HTTP application."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pymupdf
from pypdf import PdfReader
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from pdfquay.web import create_app

PAGE_COUNT = 4
START_NUMBER = 37


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72), f"PDFQUAY-NUMBER-PAGE-{page_number}", fontsize=18
            )
        document.save(path)


def post_multipart(
    url: str,
    *,
    fields: dict[str, str] | None = None,
    filename: str | None = None,
    contents: bytes | None = None,
) -> tuple[int, bytes, object]:
    boundary = "pdfquay-page-number-smoke-boundary"
    chunks: list[bytes] = []
    for name, value in (fields or {}).items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    if filename is not None:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                contents or b"",
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        f"{url}/api/number-pages",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def assert_chinese_error(
    url: str,
    *,
    expected: str,
    filename: str | None = None,
    contents: bytes | None = None,
) -> None:
    status, body, headers = post_multipart(
        url, filename=filename, contents=contents
    )
    assert status == 400, (status, body.decode(errors="replace"))
    assert headers.get_content_type() == "application/json", headers
    error = json.loads(body).get("error", "")
    assert expected in error, error
    assert any("\u4e00" <= character <= "\u9fff" for character in error), error


def assert_numbered_pdf(pdf_bytes: bytes) -> None:
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        assert document.page_count == PAGE_COUNT, document.page_count
        for index, page in enumerate(document, start=1):
            text = page.get_text()
            marker = f"PDFQUAY-NUMBER-PAGE-{index}"
            expected_number = str(START_NUMBER + index - 1)
            assert marker in text, (index, text)

            spans = [
                span
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line["spans"]
                if "".join(span["text"].split()) == expected_number
            ]
            assert len(spans) == 1, (expected_number, text)
            x0, y0, x1, _y1 = spans[0]["bbox"]
            assert x0 > page.rect.width * 0.75, (expected_number, spans[0]["bbox"])
            assert x1 > page.rect.width * 0.9, (expected_number, spans[0]["bbox"])
            assert y0 > page.rect.height * 0.75, (expected_number, spans[0]["bbox"])


def wait_until_ready(url: str) -> None:
    deadline = time.monotonic() + 10
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError) as error:
            last_error = error
            time.sleep(0.05)
    raise AssertionError(f"The local Flask app did not start: {last_error}")


def browser_launch_options(playwright: object) -> dict[str, object]:
    executable = Path(playwright.chromium.executable_path)
    if executable.is_file():
        return {"headless": True}

    browser_cache = Path(
        os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH",
            Path.home() / ".cache" / "ms-playwright",
        )
    )
    candidates = sorted(
        [
            *browser_cache.glob("chromium-*/chrome-linux64/chrome"),
            *browser_cache.glob("chromium-*/chrome-linux/chrome"),
        ]
    )
    if not candidates:
        raise AssertionError(f"No preinstalled Chromium was found in {browser_cache}")
    return {"headless": True, "executable_path": str(candidates[-1])}


def exercise_web_download(
    url: str, source: Path, output: Path, screenshot: Path | None = None
) -> None:
    browser_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.on("pageerror", lambda error: browser_errors.append(str(error)))
        page.on(
            "console",
            lambda message: browser_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            page.locator("#file-input").set_input_files(str(source))
            page.locator("#download").wait_for(state="visible")
            page.wait_for_function(
                "document.querySelector('#download').disabled === false",
                timeout=30000,
            )
            page.locator("#start").fill(str(START_NUMBER))
            page.locator('label:has(input[name="position"][value="right"])').click()

            with page.expect_download(timeout=30000) as download_event:
                page.locator("#download").click()
            download = download_event.value
            download.save_as(output)
            assert download.suggested_filename == f"已编号_{source.name}"
            page.wait_for_function(
                "document.querySelector('#status').textContent.includes('已下载')",
                timeout=30000,
            )
            if screenshot:
                page.screenshot(path=str(screenshot), full_page=True)
            assert not browser_errors, "Browser errors:\n" + "\n".join(browser_errors)
        finally:
            context.close()
            browser.close()


def verify_with_pypdf(pdf_path: Path) -> str:
    reader = PdfReader(pdf_path)
    assert len(reader.pages) == PAGE_COUNT, len(reader.pages)
    markers = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        marker = f"PDFQUAY-NUMBER-PAGE-{index}"
        assert marker in text, (index, text)
        expected_number = str(START_NUMBER + index - 1)
        assert expected_number in text, (index, expected_number, text)
        markers.append(marker)
    assert markers == [
        f"PDFQUAY-NUMBER-PAGE-{index}" for index in range(1, PAGE_COUNT + 1)
    ], markers
    return "\n".join(
        [
            "pypdf verification: PASS",
            f"page_count: {len(reader.pages)}",
            f"page_markers_in_order: {', '.join(markers)}",
            "footer_numbers_in_order: "
            + ", ".join(
                str(START_NUMBER + index) for index in range(PAGE_COUNT)
            ),
            f"download_sha256: {hashlib.sha256(pdf_path.read_bytes()).hexdigest()}",
        ]
    ) + "\n"


def main() -> None:
    evidence_dir_setting = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    temporary_context = (
        tempfile.TemporaryDirectory(
            prefix="pdfquay-page-number-", dir=os.environ.get("TMPDIR")
        )
        if not evidence_dir_setting
        else None
    )
    if temporary_context:
        temporary = Path(temporary_context.__enter__())
    else:
        temporary = Path(evidence_dir_setting).expanduser().resolve()
        temporary.mkdir(parents=True, exist_ok=True)

    try:
        source = temporary / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()
        downloaded = temporary / "downloaded-numbered.pdf"
        screenshot = temporary / "browser-screenshot.png" if evidence_dir_setting else None

        server = make_server("127.0.0.1", 0, create_app(), threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}"
        try:
            wait_until_ready(url)
            exercise_web_download(url, source, downloaded, screenshot)
            assert downloaded.is_file(), "The browser did not download a PDF"
            assert_numbered_pdf(downloaded.read_bytes())
            verification = verify_with_pypdf(downloaded)
            if evidence_dir_setting:
                (temporary / "pypdf-verification.txt").write_text(
                    verification, encoding="utf-8"
                )

            status, numbered_bytes, headers = post_multipart(
                url,
                fields={"position": "right", "start": str(START_NUMBER)},
                filename=source.name,
                contents=source_bytes,
            )
            assert status == 200, (status, numbered_bytes.decode(errors="replace"))
            assert headers.get_content_type() == "application/pdf", headers
            assert_numbered_pdf(numbered_bytes)

            assert_chinese_error(url, expected="请先选择一个 PDF 文件。")
            assert_chinese_error(
                url,
                filename="empty.pdf",
                contents=b"",
                expected="无法读取 PDF，请选择有效的 PDF 文件。",
            )
            assert_chinese_error(
                url,
                filename="invalid.pdf",
                contents=b"not a PDF",
                expected="无法读取 PDF，请选择有效的 PDF 文件。",
            )
            assert source.read_bytes() == source_bytes
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            assert not thread.is_alive(), "The local Flask server did not stop"
    finally:
        if temporary_context:
            temporary_context.__exit__(None, None, None)

    print("PDFQuay 页码浏览器端到端与 HTTP 冒烟检查通过")
    if evidence_dir_setting:
        print(f"浏览器截图、下载 PDF 和 pypdf 核验记录：{temporary}")


if __name__ == "__main__":
    main()
