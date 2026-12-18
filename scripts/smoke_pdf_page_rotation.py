"""Verify selected-page rotation through the local browser application."""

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
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 5
ROTATED_PAGES = (2, 4)
EXPECTED_ROTATIONS = [0, 180, 0, 90, 0]
INVALID_RANGE = "invalid"
UI_INVALID_RANGE_ERROR = "“invalid”格式无效，请使用 1 或 2-4。"
UI_OUT_OF_RANGE_ERROR = "页码须在 1 到 5 之间。"
API_INVALID_RANGE_ERROR = "无效的页码范围：'invalid'。请使用 1、2-4 这样的格式。"
API_OUT_OF_RANGE_ERROR = "页码 6 超出 PDF 的总页数 5。"


def create_pdf(path: Path) -> None:
    """Create five labeled pages, with an existing rotation on page two."""
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72),
                f"PDFQUAY-ROTATION-PAGE-{page_number}",
                fontsize=18,
            )
            if page_number == 2:
                page.set_rotation(90)
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    if process.stdout is None:
        raise AssertionError("The service has no captured output")

    deadline = time.monotonic() + 15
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
        "The local service did not report its URL "
        f"(exit code: {process.poll()}): {output}"
    )


def browser_launch_options(playwright: object) -> dict[str, object]:
    """Use the installed Playwright browser, with a cache-path fallback."""
    executable = Path(playwright.chromium.executable_path)
    if executable.is_file():
        return {"headless": True}

    browser_cache = Path(
        os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH",
            Path.home() / ".cache" / "ms-playwright",
        )
    )
    cached_executables = sorted(
        [
            *browser_cache.glob("chromium-*/chrome-linux64/chrome"),
            *browser_cache.glob("chromium-*/chrome-linux/chrome"),
        ],
        key=lambda path: int(path.parents[1].name.removeprefix("chromium-")),
    )
    if not cached_executables:
        raise AssertionError(f"No preinstalled Chromium was found in {browser_cache}")
    return {"headless": True, "executable_path": str(cached_executables[-1])}


def assert_rotated_pdf(path: Path) -> None:
    reader = PdfReader(path)
    assert len(reader.pages) == PAGE_COUNT, len(reader.pages)

    markers = []
    rotations = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-ROTATION-PAGE-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append(int(matches[0]))
        rotations.append(page.rotation)

    assert markers == list(range(1, PAGE_COUNT + 1)), markers
    assert rotations == EXPECTED_ROTATIONS, rotations


def evidence_directory() -> Path:
    configured_directory = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    directory = (
        Path(configured_directory).expanduser().resolve()
        if configured_directory
        else Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
        / "pdfquay-page-rotation-evidence"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def assert_api_range_error(
    page: Page, url: str, source: Path, page_range: str, expected_error: str
) -> None:
    response = page.request.post(
        f"{url}/api/rotate/download",
        multipart={
            "file": {
                "name": source.name,
                "mimeType": "application/pdf",
                "buffer": source.read_bytes(),
            },
            "ranges": page_range,
            "angle": "90",
        },
    )
    assert response.status == 400, (page_range, response.status)
    body = response.json()
    assert body.get("error") == expected_error, body


def run_browser_flow(url: str, source: Path, download_path: Path, screenshot_path: Path) -> None:
    browser_errors: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.on(
            "console",
            lambda message: browser_errors.append(f"console.error: {message.text}")
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))
        page.on(
            "response",
            lambda response: browser_errors.append(
                f"HTTP {response.status}: {response.url}"
            )
            if response.status >= 500
            else None,
        )

        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            page.locator(".tool-tab[data-tool='rotate']").click()
            page.locator("#file-input").set_input_files(source)
            page.wait_for_function(
                "document.querySelector('#rotate-ranges').disabled === false",
                timeout=30000,
            )

            range_input = page.locator("#rotate-ranges")
            range_error = page.locator("#rotate-range-error")
            download_button = page.locator("#download-rotated")

            range_input.fill(INVALID_RANGE)
            assert range_error.text_content() == UI_INVALID_RANGE_ERROR
            assert range_input.get_attribute("aria-invalid") == "true"
            assert download_button.is_disabled()

            range_input.fill("6")
            assert range_error.text_content() == UI_OUT_OF_RANGE_ERROR
            assert range_input.get_attribute("aria-invalid") == "true"
            assert download_button.is_disabled()

            assert_api_range_error(page, url, source, INVALID_RANGE, API_INVALID_RANGE_ERROR)
            assert_api_range_error(page, url, source, "6", API_OUT_OF_RANGE_ERROR)

            range_input.fill(",".join(str(page_number) for page_number in ROTATED_PAGES))
            page.locator('input[name="rotate-angle"][value="90"]').check()
            assert range_error.text_content() == ""
            assert range_input.get_attribute("aria-invalid") == "false"
            assert download_button.is_enabled(), "The rotated PDF download button is disabled"
            with page.expect_download(timeout=30000) as download_event:
                download_button.click()
            download_event.value.save_as(download_path)
            page.wait_for_function(
                "document.querySelector('#status').textContent.includes('已下载')",
                timeout=30000,
            )
            page.screenshot(path=screenshot_path, full_page=True)
            assert not browser_errors, "Browser errors or HTTP 5xx:\n" + "\n".join(browser_errors)
        finally:
            context.close()
            browser.close()


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-page-rotation-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()

        source = root / "source.pdf"
        evidence = evidence_directory()
        download = evidence / "downloaded-rotated.pdf"
        screenshot = evidence / "page-rotation-after-download.png"
        download.unlink(missing_ok=True)
        create_pdf(source)
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()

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
            run_browser_flow(url, source, download, screenshot)
            assert download.is_file(), "The browser did not save the downloaded PDF"
            assert_rotated_pdf(download)
            assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash, (
                "The uploaded source PDF changed"
            )
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            if process.stdout is not None:
                process.stdout.close()

        assert not any(server_temporary.iterdir()), "The service left temporary files"

    print("PDFQuay page-rotation browser smoke test passed")
    print("UI and API range errors matched their Chinese messages")
    print("pypdf verified five pages in order and additive selected-page rotations")
    print(f"Downloaded PDF saved to {download}")
    print(f"Screenshot saved to {screenshot}")
    print(f"Source SHA-256 unchanged: {source_hash}")
    print("Browser console.error, pageerror, HTTP 5xx: 0")


if __name__ == "__main__":
    main()
