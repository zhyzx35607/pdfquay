"""Verify bookmark chapter ZIP downloads through a real Chromium browser."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Iterator

import pymupdf
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader, PdfWriter


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 12
EXPECTED_ITEMS = [
    ("前置内容", 1, 2, 2),
    ("绪论、同页补充", 3, 4, 2),
    ("重复章节", 5, 6, 2),
    ("重复章节", 7, 8, 2),
    ("末章", 9, 12, 4),
]
EXPECTED_NAMES = [
    "01_前置内容.pdf",
    "02_绪论、同页补充.pdf",
    "03_重复章节.pdf",
    "04_重复章节 (2).pdf",
    "05_末章.pdf",
]
EXPECTED_PAGE_GROUPS = [[1, 2], [3, 4], [5, 6], [7, 8], [9, 10, 11, 12]]

SPLIT_TAB = ".tool-tab[data-tool='split']"
BOOKMARK_MODE = "input[name='split-mode'][value='bookmark']"
FILE_INPUT = "#file-input"
BOOKMARK_STATUS = "#bookmark-split-status"
BOOKMARK_ITEMS = "#bookmark-split-items"
DOWNLOAD_BUTTON = "#download-batch-split"


class Service:
    def __init__(self, process: subprocess.Popen[bytes]):
        self.process = process
        self.lines: list[str] = []
        self.ready = threading.Event()
        self.url: str | None = None
        self.reader = threading.Thread(target=self._read_output, daemon=True)
        self.reader.start()

    def _read_output(self) -> None:
        if self.process.stdout is None:
            return
        url_pattern = re.compile(r"http://127\.0\.0\.1:\d+")
        for raw_line in iter(self.process.stdout.readline, b""):
            line = raw_line.decode(errors="replace")
            self.lines.append(line)
            match = url_pattern.search(line)
            if match and self.url is None:
                self.url = match.group(0)
                self.ready.set()

    def wait_url(self, timeout: float = 20) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready.wait(0.1):
                assert self.url is not None
                return self.url
            if self.process.poll() is not None:
                break
        raise AssertionError(
            "The local Flask service did not report its URL "
            f"(exit code: {self.process.poll()}): {''.join(self.lines)}"
        )

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.reader.join(timeout=3)
        if self.process.stdout is not None:
            self.process.stdout.close()


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page()
            page.insert_text(
                (54, 72),
                f"PDFQUAY-BOOKMARK-PAGE-{page_number:02d}",
                fontsize=18,
            )
        document.set_toc(
            [
                [1, "绪论", 3],
                [2, "研究背景", 3],
                [1, "同页补充", 3],
                [1, "重复章节", 5],
                [2, "章节说明", 5],
                [1, "重复章节", 7],
                [1, "末章", 9],
            ]
        )
        document.save(path)


def create_no_root_bookmark_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, 4):
            page = document.new_page()
            page.insert_text((54, 72), f"NO-ROOT-PAGE-{page_number}")
        document.save(path)


def create_unparseable_bookmark_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        document.new_page()
        output = io.BytesIO()
        document.save(output)
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(output.getvalue())))
    writer.add_outline_item("目标无法解析", None)
    with path.open("wb") as destination:
        writer.write(destination)


def inspect_pdf(pdf_bytes: bytes, expected_pages: list[int]) -> None:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == len(expected_pages), (len(reader.pages), expected_pages)
    actual_markers: list[int] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-BOOKMARK-PAGE-(\d{2})\b", text)
        assert len(matches) == 1, (text, matches)
        actual_markers.append(int(matches[0]))
    assert actual_markers == expected_pages, (actual_markers, expected_pages)


def browser_launch_options(playwright: Any) -> dict[str, object]:
    def find_browsers(root: Path) -> list[Path]:
        if not root.is_dir():
            return [root] if root.is_file() else []
        patterns = (
            "chromium-*/chrome-linux64/chrome",
            "chromium-*/chrome-linux/chrome",
            "chromium-*/chrome-linux64/headless_shell",
        )
        return [path for pattern in patterns for path in root.glob(pattern) if path.is_file()]

    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    candidates: list[Path] = []
    if configured and configured != "0":
        candidates.extend(find_browsers(Path(configured).expanduser()))
    else:
        package_executable = Path(playwright.chromium.executable_path)
        if package_executable.is_file():
            candidates.append(package_executable)
        candidates.extend(find_browsers(Path.home() / ".cache" / "ms-playwright"))
    if not candidates:
        location = configured or str(Path.home() / ".cache" / "ms-playwright")
        raise AssertionError(f"No preinstalled Chromium was found in {location}")
    return {"headless": True, "executable_path": str(candidates[-1])}


@contextmanager
def short_playwright_tmpdir() -> Iterator[None]:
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


def evidence_directory() -> Path:
    configured = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    base_directory = (
        Path(configured).expanduser().resolve()
        if configured
        else Path(tempfile.gettempdir()) / "pdfquay-bookmark-chapter-zip-evidence"
    )
    base_directory.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=base_directory))


def select_bookmark_mode(page: Page) -> None:
    tab = page.locator(SPLIT_TAB)
    assert tab.count() == 1
    tab.click()
    mode = page.locator(BOOKMARK_MODE)
    assert mode.count() == 1
    if not mode.is_checked():
        page.locator(f"label:has({BOOKMARK_MODE})").click()
    assert mode.is_checked()


def preview_in_browser(page: Page, source: Path):
    with page.expect_response(
        lambda response: response.url.endswith("/api/split/bookmarks/preview"),
        timeout=30_000,
    ) as response_event:
        page.locator(FILE_INPUT).set_input_files(source)
    response = response_event.value
    try:
        payload = response.json()
    except Exception:
        payload = {"error": response.text()}
    return response, payload


def parse_ui_items(page: Page) -> list[tuple[str, int, int, int]]:
    page.wait_for_function(
        """() => document.querySelectorAll('#bookmark-split-items .bookmark-split-item').length > 0""",
        timeout=30_000,
    )
    items = page.locator(f"{BOOKMARK_ITEMS} .bookmark-split-item")
    actual: list[tuple[str, int, int, int]] = []
    for index in range(items.count()):
        item = items.nth(index)
        title = item.locator("strong").inner_text().strip()
        range_text = item.locator("small").inner_text()
        match = re.search(r"第\s*(\d+)\s*(?:[–—-]\s*(\d+)\s*)?页", range_text)
        page_count_match = re.search(r"·\s*(\d+)\s*页", range_text)
        assert match and page_count_match, (title, range_text)
        start_page = int(match.group(1))
        end_page = int(match.group(2) or match.group(1))
        actual.append((title, start_page, end_page, int(page_count_match.group(1))))
    return actual


def request_preview_error(url: str, path: Path, expected_message: str) -> str:
    boundary = "pdfquay-bookmark-chapter-zip-smoke-boundary"
    body = b"".join(
        [
            f"--{boundary}\r\n".encode(),
            (
                f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            ).encode(),
            b"Content-Type: application/pdf\r\n\r\n",
            path.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ]
    )
    request = urllib.request.Request(
        f"{url}/api/split/bookmarks/preview",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raise AssertionError(
                f"{path.name}: expected HTTP 400 but got {response.status}"
            )
    except urllib.error.HTTPError as error:
        assert error.code == 400, (path.name, error.code)
        payload = json.loads(error.read().decode("utf-8"))
    message = payload.get("error", "")
    assert re.search(r"[\u4e00-\u9fff]", message), (path.name, payload)
    assert expected_message in message, (path.name, expected_message, message)
    return message


def run_browser_flow(url: str, source: Path, evidence: Path) -> Path:
    archive_path = evidence / "bookmark-chapter-download.zip"
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []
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
        page.on(
            "response",
            lambda response: http_errors.append(f"HTTP {response.status}: {response.url}")
            if response.status >= 400
            else None,
        )
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            select_bookmark_mode(page)
            response, payload = preview_in_browser(page, source)
            assert response.status == 200, payload
            assert payload.get("page_count") == PAGE_COUNT, payload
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
            (evidence / "bookmark-preview.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            page.wait_for_function(
                """() => document.querySelector('#bookmark-split-status')?.textContent.includes('共 ')""",
                timeout=30_000,
            )
            status = page.locator(BOOKMARK_STATUS).inner_text()
            assert "5 个可拆分章节（一级书签）" in status, status
            assert parse_ui_items(page) == EXPECTED_ITEMS
            assert page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]:checked").count() == 5
            assert page.locator(DOWNLOAD_BUTTON).is_enabled()
            page.screenshot(path=str(evidence / "bookmark-chapter-preview.png"), full_page=True)

            with page.expect_download(timeout=30_000) as download_event:
                page.locator(DOWNLOAD_BUTTON).click()
            download = download_event.value
            assert download.suggested_filename == "已拆分章节_smoke-bookmark-chapters.zip"
            download.save_as(archive_path)
            assert archive_path.is_file() and archive_path.stat().st_size > 0
        finally:
            context.close()
            browser.close()

    assert not console_errors, console_errors
    assert not page_errors, page_errors
    assert not http_errors, http_errors
    return archive_path


def inspect_archive(archive_path: Path, evidence: Path) -> list[str]:
    extracted = evidence / "extracted"
    extracted.mkdir()
    results: list[str] = []
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert names == EXPECTED_NAMES, names
        assert len(names) == len(set(names)), names
        assert all(re.search(r"[\u4e00-\u9fff]", name) for name in names), names
        for name, expected_pages in zip(names, EXPECTED_PAGE_GROUPS, strict=True):
            data = archive.read(name)
            inspect_pdf(data, expected_pages)
            (extracted / name).write_bytes(data)
            inspect_pdf((extracted / name).read_bytes(), expected_pages)
            results.append(f"{name}: pages {expected_pages}")
    return results


def main() -> None:
    evidence = evidence_directory()
    source = evidence / "smoke-bookmark-chapters.pdf"
    no_roots = evidence / "smoke-bookmark-no-roots.pdf"
    unparseable = evidence / "smoke-bookmark-unparseable-target.pdf"
    create_pdf(source)
    create_no_root_bookmark_pdf(no_roots)
    create_unparseable_bookmark_pdf(unparseable)
    original_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (source, no_roots, unparseable)
    }

    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="pdfquay-bookmark-chapter-zip-") as temporary:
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
            archive_path = run_browser_flow(url, source, evidence)
            errors = {
                "no_level_one_bookmarks": request_preview_error(
                    url, no_roots, "没有一级书签"
                ),
                "unparseable_target": request_preview_error(
                    url, unparseable, "目标页无法解析"
                ),
            }
            archive_results = inspect_archive(archive_path, evidence)
        finally:
            service.stop()
            (evidence / "service.log").write_text("".join(service.lines), encoding="utf-8")

        assert not any(server_temporary.iterdir()), list(server_temporary.iterdir())

    for path in (source, no_roots, unparseable):
        current_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        assert current_hash == original_hashes[path.name], (path, current_hash)

    report = (
        "Bookmark chapter ZIP real-browser smoke test: passed\n"
        "Flask UI preview and download: passed\n"
        "Level-one same-page bookmarks: merged; duplicate chapter filenames: unique\n"
        "ZIP pages independently checked with pypdf:\n"
        + "\n".join(archive_results)
        + "\nAPI validation errors:\n"
        + f"No level-one bookmarks: {errors['no_level_one_bookmarks']}\n"
        + f"Unparseable bookmark target: {errors['unparseable_target']}\n"
        + "Source SHA-256 unchanged:\n"
        + "\n".join(f"{name}: {digest}" for name, digest in original_hashes.items())
        + "\n"
    )
    (evidence / "verification.txt").write_text(report, encoding="utf-8")
    print("PDFQuay bookmark chapter ZIP real-browser smoke test passed")
    print("Verified same-page roots, preface, page order, last chapter, and Chinese filenames")
    print(f"ZIP saved to {archive_path}")
    print(f"Evidence saved under {evidence}")
    print("Source PDFs unchanged")


if __name__ == "__main__":
    main()
