"""Exercise bookmark-based chapter splitting through a real browser session."""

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
import zipfile
from pathlib import Path
from typing import Any, Iterator

import pymupdf
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader, PdfWriter


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 12
ROOT_BOOKMARKS = [
    ("重复章节", 3),
    ("重复章节", 5),
    ("第三章", 7),
    ("末章", 9),
]
EXPECTED_ITEMS = [
    ("前置内容", 1, 2, 2),
    ("重复章节", 3, 4, 2),
    ("重复章节", 5, 6, 2),
    ("第三章", 7, 8, 2),
    ("末章", 9, 12, 4),
]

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
        self.url: list[str] = []
        self.reader = threading.Thread(target=self._read_output, daemon=True)
        self.reader.start()

    def _read_output(self) -> None:
        if self.process.stdout is None:
            return
        url_pattern = re.compile(r"http://127\.0\.0\.1:(\d+)")
        for raw_line in iter(self.process.stdout.readline, b""):
            line = raw_line.decode(errors="replace")
            self.lines.append(line)
            match = url_pattern.search(line)
            if match and not self.url:
                self.url.append(match.group(0))
                self.ready.set()

    def wait_url(self, timeout: float = 20) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready.wait(0.1):
                return self.url[0]
            if self.process.poll() is not None:
                break
        raise AssertionError(
            "The local service did not report its URL "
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


def create_pdf(path: Path, *, bookmarks: bool = True, same_page: bool = False) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page()
            page.insert_text(
                (54, 72),
                f"PDFQUAY-BOOKMARK-PAGE-{page_number:02d}",
                fontsize=18,
            )
        if same_page:
            document.set_toc([[1, "同页章节甲", 3], [1, "同页章节乙", 3]])
        elif bookmarks:
            outline = [
                [1, ROOT_BOOKMARKS[0][0], ROOT_BOOKMARKS[0][1]],
                [2, "第一节：绪论", 3],
                [1, ROOT_BOOKMARKS[1][0], ROOT_BOOKMARKS[1][1]],
                [2, "第二节：方法", 5],
                [1, ROOT_BOOKMARKS[2][0], ROOT_BOOKMARKS[2][1]],
                [2, "第三节：结果", 7],
                [1, ROOT_BOOKMARKS[3][0], ROOT_BOOKMARKS[3][1]],
                [2, "第四节：结论", 9],
            ]
            document.set_toc(outline)
        document.save(path)


def create_unparseable_bookmark_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, 3):
            page = document.new_page()
            page.insert_text(
                (54, 72), f"PDFQUAY-BOOKMARK-PAGE-{page_number:02d}", fontsize=18
            )
        output = io.BytesIO()
        document.save(output)
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(output.getvalue())))
    writer.add_outline_item("有效目标", 0)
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
        else Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
        / "pdfquay-bookmark-chapter-split-evidence"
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


def wait_for_preview_response(page: Page, path: Path):
    with page.expect_response(
        lambda response: response.url.endswith("/api/split/bookmarks/preview"),
        timeout=30_000,
    ) as response_event:
        page.locator(FILE_INPUT).set_input_files(path)
    response = response_event.value
    try:
        payload = response.json()
    except Exception:
        payload = {"error": response.text()}
    return response, payload


def wait_for_status(page: Page, *, error: bool = False) -> str:
    status = page.locator(BOOKMARK_STATUS)
    page.wait_for_function(
        """({selector, error}) => {
          const node = document.querySelector(selector);
          if (!node || !node.textContent.trim()) return false;
          return error ? node.classList.contains('is-error')
            : node.textContent.includes('共 ');
        }""",
        arg={"selector": BOOKMARK_STATUS, "error": error},
        timeout=30_000,
    )
    return status.inner_text().strip()


def parse_ui_items(page: Page) -> list[tuple[str, int, int, int]]:
    items = page.locator(f"{BOOKMARK_ITEMS} .bookmark-split-item")
    page.wait_for_function(
        """() => document.querySelectorAll('#bookmark-split-items .bookmark-split-item').length > 0""",
        timeout=30_000,
    )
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


def assert_error_case(
    page: Page,
    source: Path,
    evidence: Path,
    screenshot_name: str,
    expected_error: str,
    expected_status_text: str | None = None,
) -> str:
    response, payload = wait_for_preview_response(page, source)
    assert response.status == 400, (source, response.status, payload)
    error = payload.get("error", "") if isinstance(payload, dict) else ""
    assert re.search(r"[\u4e00-\u9fff]", error), (source, payload)
    if expected_error:
        assert expected_error in error, (expected_error, error)
    status_text = wait_for_status(page, error=True)
    expected_display = expected_status_text or error
    assert expected_display in status_text, (expected_display, status_text)
    assert page.locator(f"{BOOKMARK_ITEMS} .bookmark-split-item").count() == 0
    assert page.locator(DOWNLOAD_BUTTON).is_disabled()
    page.screenshot(path=str(evidence / screenshot_name), full_page=True)
    return error


def run_browser_flow(
    url: str,
    source: Path,
    no_bookmarks_source: Path,
    same_page_source: Path,
    unparseable_source: Path,
    evidence: Path,
) -> tuple[Path, Path, dict[str, Any], list[str], int, int]:
    browser_errors: list[str] = []
    console_errors: list[str] = []
    expected_preview_errors: list[str] = []
    partial_archive_path = evidence / "bookmark-chapter-split-selected.zip"
    archive_path = evidence / "bookmark-chapter-split-complete.zip"
    diagnostics_path = evidence / "browser-diagnostics.txt"
    errors: dict[str, Any] = {}
    try:
        with short_playwright_tmpdir(), sync_playwright() as playwright:
            browser = playwright.chromium.launch(**browser_launch_options(playwright))
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.on(
                "console",
                lambda message: console_errors.append(
                    f"console.error: {message.text} ({message.location})"
                ) if message.type == "error" else None,
            )
            page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))

            def record_response(response) -> None:
                if response.status == 400 and response.url.endswith(
                    "/api/split/bookmarks/preview"
                ):
                    expected_preview_errors.append(response.url)
                elif response.status >= 400:
                    browser_errors.append(f"HTTP {response.status}: {response.url}")

            page.on("response", record_response)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                select_bookmark_mode(page)
                preview_response, preview_payload = wait_for_preview_response(page, source)
                assert preview_response.status == 200, preview_payload
                assert preview_payload.get("page_count") == PAGE_COUNT, preview_payload
                api_items = [
                    (
                        item["title"],
                        item["start_page"],
                        item["end_page"],
                        item["page_count"],
                    )
                    for item in preview_payload["items"]
                ]
                assert api_items == EXPECTED_ITEMS, api_items
                (evidence / "bookmark-preview.json").write_text(
                    json.dumps(preview_payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )

                status_text = wait_for_status(page)
                assert "5 个可拆分章节" in status_text, status_text
                ui_items = parse_ui_items(page)
                assert ui_items == EXPECTED_ITEMS, ui_items
                assert page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]:checked").count() == 5
                download_button = page.locator(DOWNLOAD_BUTTON)
                checkboxes = page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]")
                for index in range(checkboxes.count()):
                    checkboxes.nth(index).uncheck()
                assert page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]:checked").count() == 0
                assert "已选择 0 个" in page.locator(BOOKMARK_STATUS).inner_text()
                assert download_button.is_disabled()
                for index in (0, 1, 4):
                    checkboxes.nth(index).check()
                assert page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]:checked").count() == 3
                assert "已选择 3 个" in page.locator(BOOKMARK_STATUS).inner_text()
                assert download_button.is_enabled()
                page.screenshot(
                    path=str(evidence / "bookmark-chapter-split-selected.png"), full_page=True
                )
                with page.expect_download(timeout=30_000) as download_event:
                    download_button.click()
                partial_download = download_event.value
                assert partial_download.suggested_filename == "已拆分章节_smoke-bookmark-chapters.zip"
                partial_download.save_as(partial_archive_path)
                assert partial_archive_path.is_file() and partial_archive_path.stat().st_size > 0

                for index in range(checkboxes.count()):
                    checkboxes.nth(index).check()
                assert page.locator(f"{BOOKMARK_ITEMS} input[type=checkbox]:checked").count() == 5
                assert "已选择 5 个" in page.locator(BOOKMARK_STATUS).inner_text()
                page.screenshot(
                    path=str(evidence / "bookmark-chapter-split-valid.png"), full_page=True
                )
                with page.expect_download(timeout=30_000) as download_event:
                    download_button.click()
                complete_download = download_event.value
                assert complete_download.suggested_filename == "已拆分章节_smoke-bookmark-chapters.zip"
                complete_download.save_as(archive_path)
                assert archive_path.is_file() and archive_path.stat().st_size > 0

                errors["no_bookmarks"] = assert_error_case(
                    page,
                    no_bookmarks_source,
                    evidence,
                    "bookmark-chapter-split-no-bookmarks.png",
                    "没有一级书签",
                    "请切换到“手动输入范围”按页码拆分。",
                )
                same_page_response, same_page_payload = wait_for_preview_response(
                    page, same_page_source
                )
                assert same_page_response.status == 200, same_page_payload
                assert same_page_payload["items"] == [
                    {
                        "id": "preface",
                        "title": "前置内容",
                        "start_page": 1,
                        "end_page": 2,
                        "page_count": 2,
                    },
                    {
                        "id": "chapter-1",
                        "title": "同页章节甲、同页章节乙",
                        "start_page": 3,
                        "end_page": 12,
                        "page_count": 10,
                    }
                ], same_page_payload
                assert wait_for_status(page)
                assert parse_ui_items(page) == [
                    ("前置内容", 1, 2, 2),
                    ("同页章节甲、同页章节乙", 3, 12, 10),
                ]
                page.screenshot(
                    path=str(evidence / "bookmark-chapter-split-same-page-merged.png"),
                    full_page=True,
                )
                errors["same_page_merged"] = "同页一级书签已合并为一个章节"
                errors["unparseable_target"] = assert_error_case(
                    page,
                    unparseable_source,
                    evidence,
                    "bookmark-chapter-split-unparseable-target.png",
                    "第 2 个一级书签",
                )
            finally:
                context.close()
                browser.close()
    finally:
        diagnostics_path.write_text(
            "\n".join([*browser_errors, *console_errors])
            + ("\n" if browser_errors or console_errors else ""),
            encoding="utf-8",
        )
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
    if len(expected_resource_errors) > len(expected_preview_errors):
        browser_errors.extend(expected_resource_errors[len(expected_preview_errors) :])
    browser_errors.extend(unexpected_console_errors)
    if len(expected_preview_errors) != 2:
        browser_errors.append(
            f"Expected two explicit invalid-bookmark responses, received {len(expected_preview_errors)}"
        )
    diagnostics_path.write_text(
        "\n".join(
            [
                *[
                    f"expected validation response: HTTP 400 {url}"
                    for url in expected_preview_errors
                ],
                *[
                    f"expected browser resource error: {message}"
                    for message in expected_resource_errors[: len(expected_preview_errors)]
                ],
                *browser_errors,
                *unexpected_console_errors,
            ]
        )
        + (
            "\n"
            if expected_preview_errors
            or expected_resource_errors
            or browser_errors
            or unexpected_console_errors
            else ""
        ),
        encoding="utf-8",
    )
    if browser_errors:
        raise AssertionError("Unexpected browser errors or HTTP failures:\n" + "\n".join(browser_errors))
    return (
        partial_archive_path,
        archive_path,
        errors,
        browser_errors,
        len(expected_preview_errors),
        len(expected_resource_errors),
    )


def inspect_archive(
    archive_path: Path,
    evidence: Path,
    expected_names: list[str],
    expected_groups: list[list[int]],
) -> list[str]:
    extraction_directory = evidence / f"extracted-{archive_path.stem}"
    extraction_directory.mkdir(parents=True, exist_ok=True)
    results: list[str] = []
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist() == expected_names, archive.namelist()
        assert len(archive.namelist()) == len(set(archive.namelist()))
        for name, expected_pages in zip(expected_names, expected_groups, strict=True):
            data = archive.read(name)
            inspect_pdf(data, expected_pages)
            output_path = extraction_directory / name
            output_path.write_bytes(data)
            inspect_pdf(output_path.read_bytes(), expected_pages)
            results.append(f"{name}: {len(expected_pages)} pages; markers={expected_pages}")
    return results


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    evidence = evidence_directory()

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-bookmark-chapters-", dir=environment.get("TMPDIR")
    ) as temporary:
        temporary_root = Path(temporary)
        server_temporary = temporary_root / "server-temp"
        server_temporary.mkdir()
        source = evidence / "smoke-bookmark-chapters.pdf"
        no_bookmarks_source = evidence / "smoke-bookmark-no-roots.pdf"
        same_page_source = evidence / "smoke-bookmark-same-page-roots.pdf"
        unparseable_source = evidence / "smoke-bookmark-unparseable-target.pdf"
        create_pdf(source)
        create_pdf(no_bookmarks_source, bookmarks=False)
        create_pdf(same_page_source, same_page=True)
        create_unparseable_bookmark_pdf(unparseable_source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).hexdigest()
        no_bookmarks_bytes = no_bookmarks_source.read_bytes()
        same_page_bytes = same_page_source.read_bytes()
        unparseable_bytes = unparseable_source.read_bytes()

        environment["TMPDIR"] = str(server_temporary)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        service = Service(process)
        service_log = evidence / "service.log"
        try:
            url = service.wait_url()
            (
                partial_archive_path,
                archive_path,
                errors,
                browser_errors,
                expected_error_responses,
                expected_console_error_logs,
            ) = run_browser_flow(
                url,
                source,
                no_bookmarks_source,
                same_page_source,
                unparseable_source,
                evidence,
            )
            partial_archive_results = inspect_archive(
                partial_archive_path,
                evidence,
                ["01_前置内容.pdf", "02_重复章节.pdf", "03_末章.pdf"],
                [[1, 2], [3, 4], [9, 10, 11, 12]],
            )
            archive_results = inspect_archive(
                archive_path,
                evidence,
                [
                    "01_前置内容.pdf",
                    "02_重复章节.pdf",
                    "03_重复章节 (2).pdf",
                    "04_第三章.pdf",
                    "05_末章.pdf",
                ],
                [[1, 2], [3, 4], [5, 6], [7, 8], [9, 10, 11, 12]],
            )
        finally:
            service.stop()
            service_log.write_text("".join(service.lines), encoding="utf-8")

        assert source.read_bytes() == source_bytes
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        assert no_bookmarks_source.read_bytes() == no_bookmarks_bytes
        assert same_page_source.read_bytes() == same_page_bytes
        assert unparseable_source.read_bytes() == unparseable_bytes
        assert not any(server_temporary.iterdir()), list(server_temporary.iterdir())

    report = (
        "Bookmark chapter split real-browser smoke test: passed\n"
        "Main source: 12 pages; bookmark ranges: 1-2, 3-4, 5-6, 7-8, 9-12\n"
        "Selected ZIP independently verified with pypdf:\n"
        + "\n".join(partial_archive_results)
        + "\nComplete ZIP independently verified with pypdf:\n"
        + "\n".join(archive_results)
        + "\nError cases:\n"
        + f"No level-one bookmarks: {errors['no_bookmarks']}\n"
        + f"Same-page level-one bookmarks: {errors['same_page_merged']}\n"
        + f"Unparseable bookmark target: {errors['unparseable_target']}\n"
        + f"Source SHA-256 unchanged: {source_hash}\n"
        + f"Unexpected browser console.error, pageerror, HTTP failures: {len(browser_errors)}\n"
        + f"Expected invalid-preview HTTP 400 responses: {expected_error_responses}\n"
        + f"Expected browser HTTP 400 console logs: {expected_console_error_logs}\n"
    )
    (evidence / "verification.txt").write_text(report, encoding="utf-8")
    print("PDFQuay bookmark chapter split browser smoke test passed")
    print("Verified selection, preface, merged bookmarks, safe duplicate names, and invalid bookmarks")
    print(f"Selected ZIP saved to {partial_archive_path}")
    print(f"Complete ZIP saved to {archive_path}")
    print(f"Screenshots, logs, extracted PDFs, and report saved under {evidence}")
    print(f"Source SHA-256 unchanged: {source_hash}")


if __name__ == "__main__":
    main()
