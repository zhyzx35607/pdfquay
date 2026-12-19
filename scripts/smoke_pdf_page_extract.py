"""Verify ordered PDF page extraction through the local browser application."""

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
from playwright.sync_api import sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 5
SELECTION = "4,2-3,2"
EXPECTED_PAGES = [4, 2, 3, 2]
SOURCE_ROTATIONS = [0, 90, 180, 270, 0]


def create_pdf(path: Path) -> None:
    """Create labeled pages with distinct source rotations."""
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72),
                f"PDFQUAY-EXTRACT-PAGE-{page_number}",
                fontsize=18,
            )
            page.set_rotation(SOURCE_ROTATIONS[page_number - 1])
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read the local URL printed by the Flask development server."""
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
    """Use Playwright's installed Chromium, with a cache-path fallback."""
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


def assert_extracted_pdf(path: Path) -> None:
    reader = PdfReader(path)
    assert len(reader.pages) == len(EXPECTED_PAGES), len(reader.pages)

    markers = []
    rotations = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-EXTRACT-PAGE-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append(int(matches[0]))
        rotations.append(page.rotation)

    expected_rotations = [SOURCE_ROTATIONS[page - 1] for page in EXPECTED_PAGES]
    assert markers == EXPECTED_PAGES, markers
    assert rotations == expected_rotations, rotations


def run_browser_flow(url: str, source: Path, download_path: Path) -> None:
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
            page.locator(".tool-tab[data-tool='extract']").click()
            page.locator("#file-input").set_input_files(source)

            ranges = page.locator("#extract-ranges")
            page.wait_for_function(
                "document.querySelector('#extract-ranges').disabled === false",
                timeout=30000,
            )
            ranges.fill(SELECTION)

            expected_labels = [
                f"输出第 {output_page} 页，原 PDF 第 {source_page} 页"
                for output_page, source_page in enumerate(EXPECTED_PAGES, start=1)
            ]
            page.wait_for_function(
                "expected => Array.from(document.querySelectorAll('#extract-page-list li'))"
                ".map(item => item.textContent).join('\\n') === expected.join('\\n')",
                arg=expected_labels,
                timeout=30000,
            )

            download_button = page.locator("#download-extracted")
            assert download_button.is_enabled(), "The extracted PDF download button is disabled"
            with page.expect_download(timeout=30000) as download_event:
                download_button.click()
            download_event.value.save_as(download_path)
            page.wait_for_function(
                "document.querySelector('#status').textContent.includes('已下载提取后的 PDF')",
                timeout=30000,
            )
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
        prefix="pdfquay-page-extract-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        source = root / "source.pdf"
        download = root / "downloaded-extracted.pdf"
        create_pdf(source)
        source_hash = hashlib.sha256(source.read_bytes()).digest()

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
            run_browser_flow(url, source, download)
            assert download.is_file(), "The browser did not save the downloaded PDF"
            assert_extracted_pdf(download)
            assert hashlib.sha256(source.read_bytes()).digest() == source_hash, (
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

    print("PDFQuay page-extract browser smoke test passed")
    print(f"pypdf verified page order {EXPECTED_PAGES} and preserved source rotations")
    print(f"Source SHA-256 unchanged: {source_hash.hex()}")
    print("Browser console.error, pageerror, HTTP 5xx: 0")


if __name__ == "__main__":
    main()
