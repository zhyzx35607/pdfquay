"""通过真实 HTTP 和浏览器流程验证指定页面旋转与下载。"""

from __future__ import annotations

import hashlib
import os
import re
import select
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pymupdf
from pypdf import PdfReader
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
PAGE_COUNT = 5
SELECTED_PAGES = (2, 4)
ANGLE = 90
SOURCE_ROTATIONS = (0, 90, 0, 90, 0)
EXPECTED_ROTATIONS = (0, 180, 0, 180, 0)
MARKER = re.compile(r"PDFQUAY-SMOKE-ROTATION-PAGE-(\d+)\b")


def create_source(path: Path) -> None:
    """Create a small labelled PDF with two pages already rotated."""
    with pymupdf.open() as document:
        for number, rotation in enumerate(SOURCE_ROTATIONS, start=1):
            page = document.new_page(width=612, height=792)
            page.insert_text((72, 72), f"PDFQUAY-SMOKE-ROTATION-PAGE-{number}", fontsize=18)
            page.insert_text((72, 100), f"SOURCE-ROTATION-{rotation}", fontsize=12)
            page.set_rotation(rotation)
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    if process.stdout is None:
        raise AssertionError("The PDFQuay service has no captured output")

    output = ""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.25)
        if ready:
            output += os.read(process.stdout.fileno(), 4096).decode("utf-8", "replace")
            match = re.search(r"http://127\.0\.0\.1:(\d+)", output)
            if match:
                return match.group(0)
        if process.poll() is not None:
            break
    raise AssertionError(
        f"The PDFQuay service did not report its URL (exit code {process.poll()}): {output[-4000:]}"
    )


def multipart_upload(source: Path, ranges: str, angle: int) -> tuple[bytes, dict[str, str]]:
    """Post a multipart upload with only standard-library HTTP facilities."""
    boundary = "----pdfquay-smoke-boundary"
    separator = f"--{boundary}".encode()
    parts = [
        separator,
        b'Content-Disposition: form-data; name="ranges"',
        b"",
        ranges.encode(),
        separator,
        b'Content-Disposition: form-data; name="angle"',
        b"",
        str(angle).encode(),
        separator,
        f'Content-Disposition: form-data; name="file"; filename="{source.name}"'.encode(),
        b"Content-Type: application/pdf",
        b"",
        source.read_bytes(),
        separator + b"--",
        b"",
    ]
    body = b"\r\n".join(parts)
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }
    return body, headers


def http_rotate(url: str, source: Path, output: Path) -> dict[str, str]:
    body, headers = multipart_upload(source, ",".join(map(str, SELECTED_PAGES)), ANGLE)
    request = urllib.request.Request(
        f"{url}/api/rotate/download", data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            response_headers = {key.lower(): value for key, value in response.headers.items()}
            data = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise AssertionError(f"HTTP rotation failed with {error.code}: {detail}") from error
    assert status == 200, f"Unexpected rotation status: {status}"
    assert response_headers.get("content-type", "").startswith("application/pdf"), response_headers
    assert data.startswith(b"%PDF"), "HTTP response is not a PDF"
    output.write_bytes(data)
    return response_headers


def browser_executable(playwright: Any) -> Path:
    executable = Path(playwright.chromium.executable_path)
    if executable.is_file():
        return executable
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    browser_cache = Path(configured).expanduser() if configured else Path.home() / ".cache" / "ms-playwright"
    candidates = [
        *browser_cache.glob("chromium-*/chrome-linux64/chrome"),
        *browser_cache.glob("chromium-*/chrome-linux/chrome"),
    ]
    if not candidates:
        raise AssertionError(f"No Playwright Chromium executable found in {browser_cache}")
    return max(candidates, key=lambda candidate: candidate.stat().st_mtime)


@contextmanager
def short_playwright_tmpdir() -> Iterator[None]:
    """Keep Chromium's Unix-domain socket paths below the platform limit."""
    previous_tmpdir = os.environ.get("TMPDIR")
    original_tmpdir = previous_tmpdir or tempfile.gettempdir()
    directory_fd = os.open(original_tmpdir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        proc_tmpdir = f"/proc/{os.getpid()}/fd/{directory_fd}"
        with tempfile.TemporaryDirectory(prefix="pq-", dir=proc_tmpdir) as directory:
            os.environ["TMPDIR"] = directory
            try:
                yield
            finally:
                if previous_tmpdir is None:
                    os.environ.pop("TMPDIR", None)
                else:
                    os.environ["TMPDIR"] = previous_tmpdir
    finally:
        os.close(directory_fd)


def browser_rotate(url: str, source: Path, output: Path) -> None:
    browser_errors: list[str] = []
    with short_playwright_tmpdir(), sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=str(browser_executable(playwright)))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.on("console", lambda message: browser_errors.append(f"console: {message.text}") if message.type == "error" else None)
        page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))
        page.on("response", lambda response: browser_errors.append(f"HTTP {response.status}: {response.url}") if response.status >= 500 else None)
        try:
            page.goto(url, wait_until="networkidle", timeout=30_000)
            page.locator(".tool-tab[data-tool='rotate']").click()
            page.locator("#file-input").set_input_files(source)
            ranges = page.locator("#rotate-ranges")
            ranges.wait_for(state="visible", timeout=30_000)
            page.wait_for_function("document.querySelector('#rotate-ranges').disabled === false", timeout=30_000)
            ranges.fill(",".join(map(str, SELECTED_PAGES)))
            page.locator('input[name="rotate-angle"][value="90"]').check()
            assert page.locator("#rotate-range-error").inner_text() == ""
            summary = page.locator("#rotate-summary").inner_text()
            assert f"{len(SELECTED_PAGES)} 页" in summary, summary
            assert f"{ANGLE}°" in summary, summary
            assert page.locator("#download-rotated").is_enabled()
            with page.expect_download(timeout=30_000) as download_event:
                page.locator("#download-rotated").click()
            download_event.value.save_as(output)
            page.wait_for_function("document.querySelector('#status').textContent.includes('已下载旋转后的 PDF')", timeout=30_000)
            assert not browser_errors, "Browser errors or HTTP 5xx: " + "; ".join(browser_errors)
        finally:
            context.close()
            browser.close()


def assert_pdf(path: Path, expected_rotations: tuple[int, ...]) -> None:
    reader = PdfReader(path)
    assert len(reader.pages) == PAGE_COUNT, f"{path} has {len(reader.pages)} pages"
    markers: list[int] = []
    rotations: list[int] = []
    for page in reader.pages:
        matches = MARKER.findall(page.extract_text() or "")
        assert len(matches) == 1, f"Expected one page marker, got {matches} in {path}"
        markers.append(int(matches[0]))
        rotations.append(int(page.rotation or 0) % 360)
    assert markers == list(range(1, PAGE_COUNT + 1)), markers
    assert tuple(rotations) == expected_rotations, (
        f"Unexpected page rotations in {path}: {rotations}, expected {expected_rotations}"
    )


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), environment.get("PYTHONPATH", ""))))
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="pdfquay-page-rotation-") as temporary:
        root = Path(temporary)
        source = root / "source.pdf"
        http_output = root / "http-rotated.pdf"
        browser_output = root / "browser-rotated.pdf"
        create_source(source)
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        process = subprocess.Popen(
            [sys.executable, "-m", "pdfquay", "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            response_headers = http_rotate(url, source, http_output)
            assert_pdf(http_output, EXPECTED_ROTATIONS)
            browser_rotate(url, source, browser_output)
            assert_pdf(browser_output, EXPECTED_ROTATIONS)
            assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash, "Source PDF changed"
            print("PDFQuay 指定页面旋转 HTTP 与浏览器冒烟检查通过")
            print(f"HTTP 内容类型：{response_headers['content-type']}")
            print(f"选中页面：{SELECTED_PAGES}，角度：{ANGLE}°")
            print(f"输出旋转角度：{EXPECTED_ROTATIONS}")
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


if __name__ == "__main__":
    main()
