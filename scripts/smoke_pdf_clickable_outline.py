"""Exercise the clickable outline UI and core PDF download APIs."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections.abc import Sequence
from email.message import Message
from pathlib import Path
from typing import Any

import pymupdf
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 5
EXPECTED_OUTLINE = [
    (1, "Existing Introduction", 2),
    (2, "Existing Details", 3),
    (1, "Existing Appendix", 5),
    (1, "Clickable Added Chapter One", 1),
    (1, "Clickable Added Chapter Two", 4),
    (1, "Clickable Added Chapter Three", 3),
]
ADDED_OUTLINE = [
    ("Clickable Added Chapter One", 1),
    ("Clickable Added Chapter Two", 4),
    ("Clickable Added Chapter Three", 3),
]
EXPECTED_API_SPLITS = ([1, 2], [4, 5])
EXPECTED_SOURCE_ROTATIONS = [0, 0, 0, 90, 0]


def make_evidence_directory() -> Path:
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    temporary_root.mkdir(parents=True, exist_ok=True)
    return Path(
        tempfile.mkdtemp(prefix="pdfquay-clickable-outline-", dir=temporary_root)
    ).resolve()


def configure_logging(evidence_directory: Path) -> logging.Logger:
    logger = logging.getLogger("pdfquay-clickable-outline-smoke")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    file_handler = logging.FileHandler(evidence_directory / "run.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def create_source_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72), f"PDFQUAY-OUTLINE-PAGE-{page_number}", fontsize=18
            )
            if page_number == 4:
                page.set_rotation(90)
        document.set_toc(
            [
                [1, "Existing Introduction", 2],
                [2, "Existing Details", 3],
                [1, "Existing Appendix", 5],
            ]
        )
        document.save(path)


def create_merge_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, 3):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72), f"PDFQUAY-MERGE-SECONDARY-PAGE-{page_number}", fontsize=18
            )
        document.save(path)


def service_output_reader(
    process: subprocess.Popen[bytes], log_path: Path
) -> tuple[threading.Event, list[str], threading.Thread]:
    if process.stdout is None:
        raise AssertionError("The service process has no captured output")

    ready = threading.Event()
    state: list[str] = []
    state_lock = threading.Lock()

    def copy_output() -> None:
        assert process.stdout is not None
        with log_path.open("a", encoding="utf-8") as log_file:
            while True:
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    return
                text = chunk.decode(errors="replace")
                log_file.write(text)
                log_file.flush()
                with state_lock:
                    state.append(text)
                    if re.search(r"http://127\.0\.0\.1:(\d+)", "".join(state)):
                        ready.set()

    thread = threading.Thread(
        target=copy_output, name="pdfquay-service-log", daemon=True
    )
    thread.start()
    return ready, state, thread


def service_url_from_log(
    process: subprocess.Popen[bytes],
    ready: threading.Event,
    state: list[str],
    timeout: float = 20,
) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ready.wait(timeout=0.25):
            match = re.search(r"http://127\.0\.0\.1:(\d+)", "".join(state))
            if match:
                return match.group(0)
        if process.poll() is not None:
            break
    raise AssertionError(
        "The local service did not report its URL "
        f"(exit code: {process.poll()}): {''.join(state)}"
    )


def wait_for_service(url: str) -> None:
    deadline = time.monotonic() + 15
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
                last_error = AssertionError(f"Homepage returned HTTP {response.status}")
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
        time.sleep(0.2)
    raise AssertionError(f"The local service did not become ready: {last_error}")


def browser_launch_options(playwright: Any) -> dict[str, Any]:
    executable = Path(playwright.chromium.executable_path)
    if executable.is_file():
        return {"headless": True}

    browser_cache = Path(
        os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH", Path.home() / ".cache" / "ms-playwright"
        )
    )
    cached_executables = [
        *browser_cache.glob("chromium-*/chrome-linux64/chrome"),
        *browser_cache.glob("chromium-*/chrome-linux/chrome"),
    ]
    if not cached_executables:
        raise AssertionError(f"No preinstalled Chromium was found in {browser_cache}")

    def browser_revision(path: Path) -> int:
        try:
            return int(path.parents[1].name.removeprefix("chromium-"))
        except ValueError:
            return -1

    selected = max(cached_executables, key=browser_revision)
    return {"headless": True, "executable_path": str(selected)}


def flatten_outline(
    reader: PdfReader, outline: Sequence[Any], level: int = 1
) -> list[tuple[int, str, int]]:
    entries: list[tuple[int, str, int]] = []
    for item in outline:
        if isinstance(item, list):
            entries.extend(flatten_outline(reader, item, level + 1))
            continue
        title = str(getattr(item, "title", ""))
        page_index = reader.get_destination_page_number(item)
        assert page_index >= 0, f"Bookmark {title!r} has no page destination"
        entries.append((level, title, page_index + 1))
    return entries


def page_rotations(pdf_bytes: bytes) -> list[int]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return [int(page.rotation or 0) for page in reader.pages]


def assert_pdf_pages(
    pdf_bytes: bytes, expected_markers: Sequence[str], *, label: str
) -> None:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == len(expected_markers), (
        label,
        len(reader.pages),
        len(expected_markers),
    )
    actual_markers = [
        re.findall(r"(PDFQUAY-[A-Z-]+-\d+)\b", page.extract_text() or "")
        for page in reader.pages
    ]
    assert actual_markers == [[marker] for marker in expected_markers], (
        label,
        actual_markers,
    )


def post_multipart(
    url: str,
    endpoint: str,
    uploads: Sequence[tuple[str, str, bytes]],
    fields: Sequence[tuple[str, str]],
    response_path: Path,
) -> tuple[int, bytes, Message]:
    boundary = f"pdfquay-clickable-outline-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for field_name, filename, contents in uploads:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                (
                    f'Content-Disposition: form-data; name="{field_name}"; '
                    f'filename="{filename}"\r\n'
                ).encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                contents,
                b"\r\n",
            ]
        )
    for field_name, value in fields:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{field_name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        f"{url}{endpoint}",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            body = response.read()
            headers = response.headers
    except urllib.error.HTTPError as error:
        status = error.code
        body = error.read()
        headers = error.headers
    response_path.write_bytes(body)
    return status, body, headers


def assert_http_download(
    status: int,
    body: bytes,
    headers: Message,
    expected_type: str,
    label: str,
) -> None:
    assert status == 200, (label, status, body.decode(errors="replace"))
    assert headers.get_content_type() == expected_type, (
        label,
        headers.get_content_type(),
    )
    assert "attachment" in headers.get("Content-Disposition", "").lower(), (
        label,
        headers.get("Content-Disposition"),
    )


def exercise_api_regressions(
    url: str,
    source_path: Path,
    source_bytes: bytes,
    merge_path: Path,
    merge_bytes: bytes,
    evidence_directory: Path,
    logger: logging.Logger,
) -> None:
    split_path = evidence_directory / "split-api.zip"
    split_status, split_bytes, split_headers = post_multipart(
        url,
        "/api/split/download",
        [("file", source_path.name, source_bytes)],
        [("ranges", "1-2"), ("ranges", "4-5")],
        split_path,
    )
    assert_http_download(
        split_status, split_bytes, split_headers, "application/zip", "split API"
    )
    with zipfile.ZipFile(split_path) as archive:
        expected_names = ["outline-fixture_01.pdf", "outline-fixture_02.pdf"]
        assert archive.namelist() == expected_names, archive.namelist()
        for name, pages in zip(expected_names, EXPECTED_API_SPLITS, strict=True):
            split_pdf = archive.read(name)
            assert_pdf_pages(
                split_pdf,
                [f"PDFQUAY-OUTLINE-PAGE-{page}" for page in pages],
                label=f"split member {name}",
            )
    logger.info("Split API returned the expected page groups")

    output_merge_path = evidence_directory / "merge-api.pdf"
    merge_status, merge_bytes, merge_headers = post_multipart(
        url,
        "/api/merge/download",
        [
            ("files", source_path.name, source_bytes),
            ("files", merge_path.name, merge_bytes),
        ],
        [],
        output_merge_path,
    )
    assert_http_download(
        merge_status, merge_bytes, merge_headers, "application/pdf", "merge API"
    )
    merged_reader = PdfReader(io.BytesIO(merge_bytes))
    assert len(merged_reader.pages) == PAGE_COUNT + 2, len(merged_reader.pages)
    expected_merged_markers = [
        *(f"PDFQUAY-OUTLINE-PAGE-{page}" for page in range(1, PAGE_COUNT + 1)),
        "PDFQUAY-MERGE-SECONDARY-PAGE-1",
        "PDFQUAY-MERGE-SECONDARY-PAGE-2",
    ]
    assert_pdf_pages(merge_bytes, expected_merged_markers, label="merge API")
    logger.info("Merge API returned the source and secondary pages in upload order")

    rotation_path = evidence_directory / "rotate-api.pdf"
    rotation_status, rotation_bytes, rotation_headers = post_multipart(
        url,
        "/api/rotate/download",
        [("file", source_path.name, source_bytes)],
        [("ranges", "2,4"), ("angle", "90")],
        rotation_path,
    )
    assert_http_download(
        rotation_status,
        rotation_bytes,
        rotation_headers,
        "application/pdf",
        "selected-page rotation API",
    )
    assert_pdf_pages(
        rotation_bytes,
        [f"PDFQUAY-OUTLINE-PAGE-{page}" for page in range(1, PAGE_COUNT + 1)],
        label="selected-page rotation API",
    )
    expected_rotations = [0, 90, 0, 180, 0]
    actual_rotations = page_rotations(rotation_bytes)
    assert actual_rotations == expected_rotations, actual_rotations
    logger.info(
        "Rotation API changed only selected pages and retained existing rotation"
    )

    empty_outline_path = evidence_directory / "empty-outline-api.json"
    empty_outline_status, empty_outline_body, empty_outline_headers = post_multipart(
        url,
        "/api/outline/download",
        [("file", source_path.name, source_bytes)],
        [("outline", "[]")],
        empty_outline_path,
    )
    assert empty_outline_status == 400, (
        "empty outline API",
        empty_outline_status,
        empty_outline_body.decode(errors="replace"),
    )
    assert empty_outline_headers.get_content_type() == "application/json", (
        "empty outline API",
        empty_outline_headers.get_content_type(),
    )
    empty_outline_error = json.loads(empty_outline_body)
    assert "目录不能为空" in empty_outline_error.get("error", ""), empty_outline_error
    logger.info("Outline API rejected an empty outline with the expected error")


def record_browser_events(
    page: Page,
    browser_events: list[str],
) -> None:
    page.on(
        "console",
        lambda message: browser_events.append(
            f"console.{message.type}: {message.text}"
        ),
    )
    page.on("pageerror", lambda error: browser_events.append(f"pageerror: {error}"))
    page.on(
        "response",
        lambda response: browser_events.append(
            f"HTTP {response.status}: {response.url}"
        )
        if response.status >= 500
        else None,
    )


def exercise_outline_ui(
    url: str,
    source_path: Path,
    result_path: Path,
    evidence_directory: Path,
    logger: logging.Logger,
) -> None:
    browser_events: list[str] = []
    browser_log_path = evidence_directory / "browser.log"

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        record_browser_events(page, browser_events)
        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            page.locator("[data-tool='outline']").click()
            page.locator("#file-input").set_input_files(source_path)
            page.wait_for_function(
                "document.querySelector('#add-outline-root').disabled === false",
                timeout=30000,
            )
            page.wait_for_function(
                "document.querySelectorAll('#outline-list [data-edit=title]').length === 3",
                timeout=30000,
            )
            logger.info("Browser uploaded the real source PDF and loaded its outline")
            assert page.locator("#page-count").inner_text() == "5 页"
            assert page.locator("#page-label").inner_text() == "第 1 页，共 5 页"
            page.screenshot(
                path=evidence_directory / "outline-loaded.png", full_page=True
            )

            existing_titles = page.locator(
                "#outline-list [data-edit='title']"
            ).evaluate_all("inputs => inputs.map(input => input.value)")
            assert existing_titles == [
                "Existing Introduction",
                "Existing Details",
                "Existing Appendix",
            ], existing_titles
            existing_pages = page.locator(
                "#outline-list [data-edit='page']"
            ).evaluate_all("inputs => inputs.map(input => input.value)")
            assert existing_pages == ["2", "3", "5"], existing_pages

            root_entries = page.locator(
                "#outline-list > .outline-tree > .outline-entry"
            )
            assert root_entries.count() == 2, root_entries.count()
            assert (
                root_entries.nth(0)
                .locator(":scope > .outline-row input[data-edit='title']")
                .input_value()
                == "Existing Introduction"
            )
            assert (
                root_entries.nth(1)
                .locator(":scope > .outline-row input[data-edit='title']")
                .input_value()
                == "Existing Appendix"
            )

            for title, target_page in ADDED_OUTLINE:
                page.locator("#add-outline-root").click()
                added_entry = root_entries.last
                added_entry.locator(
                    ":scope > .outline-row input[data-edit='title']"
                ).fill(title)
                added_entry.locator(
                    ":scope > .outline-row input[data-edit='title']"
                ).press("Tab")
                added_entry = root_entries.last
                added_page = added_entry.locator(
                    ":scope > .outline-row input[data-edit='page']"
                )
                added_page.fill(str(target_page))
                assert added_page.input_value() == str(target_page), (
                    title,
                    added_page.input_value(),
                    added_page.get_attribute("data-path"),
                    page.evaluate(
                        "outline.map(item => ({ title: item.title, page: item.page }))"
                    ),
                )
                added_page.press("Tab")
                assert added_entry.locator(
                    ":scope > .outline-row input[data-edit='page']"
                ).input_value() == str(target_page), (
                    title,
                    page.evaluate(
                        "outline.map(item => ({ title: item.title, page: item.page }))"
                    ),
                )
            logger.info(
                "Browser added outline rows in order with pages: %s",
                [target_page for _, target_page in ADDED_OUTLINE],
            )
            assert root_entries.count() == 5, root_entries.count()

            added_entry = root_entries.nth(2)
            added_title = added_entry.locator(
                ":scope > .outline-row input[data-edit='title']"
            )

            added_title.fill("   ")
            page.locator("#save-outline").click()
            page.wait_for_function(
                "document.querySelector('#status').textContent === '书签标题不能为空，请填写所有章节标题。'",
                timeout=5000,
            )
            page.screenshot(
                path=evidence_directory / "outline-empty-title-feedback.png",
                full_page=True,
            )
            logger.info("Browser showed feedback for an empty outline title")

            added_title.fill(ADDED_OUTLINE[0][0])
            added_title.press("Tab")
            added_page = root_entries.nth(2).locator(
                ":scope > .outline-row input[data-edit='page']"
            )
            added_page.fill(str(PAGE_COUNT + 1))
            added_page.press("Tab")
            page.wait_for_function(
                "document.querySelector('#status').textContent === '页码须在 1 到 5 之间。'",
                timeout=5000,
            )
            assert added_page.input_value() == str(ADDED_OUTLINE[0][1]), (
                "invalid page edit did not restore the previous page",
                added_page.input_value(),
            )
            page.screenshot(
                path=evidence_directory / "outline-out-of-range-feedback.png",
                full_page=True,
            )
            logger.info("Browser showed feedback for an out-of-range outline page")

            added_page = root_entries.nth(2).locator(
                ":scope > .outline-row input[data-edit='page']"
            )
            added_page.fill(str(ADDED_OUTLINE[0][1]))
            added_page.press("Tab")
            assert added_page.input_value() == str(ADDED_OUTLINE[0][1]), (
                added_page.input_value()
            )
            assert page.locator("#save-outline").is_enabled()

            actual_titles = page.locator(
                "#outline-list [data-edit='title']"
            ).evaluate_all("inputs => inputs.map(input => input.value)")
            assert actual_titles == [
                "Existing Introduction",
                "Existing Details",
                "Existing Appendix",
                *(title for title, _ in ADDED_OUTLINE),
            ], actual_titles
            actual_pages = page.locator(
                "#outline-list [data-edit='page']"
            ).evaluate_all("inputs => inputs.map(input => input.value)")
            assert actual_pages == [
                "2",
                "3",
                "5",
                *(str(target_page) for _, target_page in ADDED_OUTLINE),
            ], actual_pages
            actual_model = page.evaluate(
                """
                outline.flatMap((item) => [
                  { title: item.title, page: Number(item.page) },
                  ...item.children.map((child) => ({ title: child.title, page: Number(child.page) })),
                ])
                """
            )
            assert actual_model == [
                {"title": "Existing Introduction", "page": 2},
                {"title": "Existing Details", "page": 3},
                {"title": "Existing Appendix", "page": 5},
                *(
                    {"title": title, "page": target_page}
                    for title, target_page in ADDED_OUTLINE
                ),
            ], actual_model

            jump_targets = [
                ("0", 2),
                ("0.0", 3),
                ("1", 5),
                ("2", 1),
                ("3", 4),
                ("4", 3),
            ]
            for path, target_page in jump_targets:
                page.locator(
                    f"#outline-list button[data-action='jump'][data-path='{path}']"
                ).click()
                page.wait_for_function(
                    f"document.querySelector('#page-label').textContent === '第 {target_page} 页，共 5 页'",
                    timeout=10000,
                )
                assert page.locator("#page-label").inner_text() == (
                    f"第 {target_page} 页，共 5 页"
                )
            logger.info("Browser verified accurate jumps for all original and added bookmarks")

            with page.expect_download(timeout=30000) as download_event:
                page.locator("#save-outline").click()
            download_event.value.save_as(result_path)
            page.wait_for_function(
                "document.querySelector('#status').textContent.includes('已下载带章节书签')",
                timeout=30000,
            )
            page.screenshot(
                path=evidence_directory / "outline-downloaded.png", full_page=True
            )

            root_entries.last.locator("button[data-action='delete']").click()
            actual_titles = page.locator(
                "#outline-list [data-edit='title']"
            ).evaluate_all("inputs => inputs.map(input => input.value)")
            assert actual_titles == [
                "Existing Introduction",
                "Existing Details",
                "Existing Appendix",
                ADDED_OUTLINE[0][0],
                ADDED_OUTLINE[1][0],
            ], actual_titles
            logger.info("Browser deleted the final added outline row and preserved the remaining order")

            delete_buttons = page.locator("#outline-list button[data-action='delete']")
            while delete_buttons.count():
                count_before = delete_buttons.count()
                delete_buttons.first.click()
                count_after = delete_buttons.count()
                assert count_after < count_before, (count_before, count_after)
            assert (
                page.locator("#outline-list button[data-action='delete']").count() == 0
            )
            assert page.locator("#outline-list [data-edit='title']").count() == 0
            assert page.locator("#outline-list .outline-empty").inner_text() == (
                "还没有章节书签。可从当前预览页新增一级书签。"
            )
            page.locator("#save-outline").click()
            page.wait_for_function(
                "document.querySelector('#status').textContent === '目录不能为空，请至少添加一个章节书签。'",
                timeout=5000,
            )
            page.screenshot(
                path=evidence_directory / "outline-empty-feedback.png", full_page=True
            )
            logger.info("Browser showed feedback for an empty outline")
        finally:
            with browser_log_path.open("w", encoding="utf-8") as browser_log:
                if browser_events:
                    browser_log.write("\n".join(browser_events) + "\n")
                else:
                    browser_log.write("No browser console, page, or HTTP 5xx events.\n")
            context.close()
            browser.close()

    assert not browser_events, "Browser errors or HTTP 5xx:\n" + "\n".join(
        browser_events
    )
    logger.info("Browser outline PDF download saved to %s", result_path)


def validate_outline_download(
    path: Path, source_bytes: bytes, logger: logging.Logger
) -> None:
    result_bytes = path.read_bytes()
    reader = PdfReader(io.BytesIO(result_bytes))
    assert len(reader.pages) == PAGE_COUNT, len(reader.pages)

    page_texts = [page.extract_text() or "" for page in reader.pages]
    actual_markers: list[str] = []
    for text in page_texts:
        matches = re.findall(r"PDFQUAY-OUTLINE-PAGE-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        actual_markers.append(matches[0])
    assert actual_markers == [str(number) for number in range(1, PAGE_COUNT + 1)], (
        actual_markers
    )

    rotations = [int(page.rotation or 0) for page in reader.pages]
    assert rotations == EXPECTED_SOURCE_ROTATIONS, rotations
    actual_outline = flatten_outline(reader, reader.outline)
    assert actual_outline == EXPECTED_OUTLINE, actual_outline

    source_hash = hashlib.sha256(source_bytes).hexdigest()
    expected_hash_path = path.parent / "source.sha256"
    expected_hash_path.write_text(
        f"{source_hash}  outline-fixture.pdf\n", encoding="utf-8"
    )
    logger.info(
        "Outline download contains the expected pages, rotations, and bookmarks"
    )


def stop_service(
    process: subprocess.Popen[bytes] | None,
    log_thread: threading.Thread | None,
) -> None:
    if process is not None:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if process.stdout is not None:
            process.stdout.close()
    if log_thread is not None:
        log_thread.join(timeout=5)


def main() -> None:
    evidence_directory = make_evidence_directory()
    logger = configure_logging(evidence_directory)
    logger.info("Evidence directory: %s", evidence_directory)

    server_log_thread: threading.Thread | None = None
    process: subprocess.Popen[bytes] | None = None
    source_path = evidence_directory / "outline-fixture.pdf"
    merge_path = evidence_directory / "merge-fixture.pdf"

    try:
        create_source_pdf(source_path)
        create_merge_pdf(merge_path)
        source_bytes = source_path.read_bytes()
        merge_bytes = merge_path.read_bytes()
        source_hash = hashlib.sha256(source_bytes).hexdigest()
        (evidence_directory / "source.sha256").write_text(
            f"{source_hash}  {source_path.name}\n", encoding="utf-8"
        )
        logger.info(
            "Created %d-page source fixture with an existing outline", PAGE_COUNT
        )

        environment = os.environ.copy()
        environment["PYTHONPATH"] = os.pathsep.join(
            filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
        )
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        server_temporary = evidence_directory / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)

        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )
        ready, output_chunks, server_log_thread = service_output_reader(
            process, evidence_directory / "service.log"
        )
        url = service_url_from_log(process, ready, output_chunks)
        wait_for_service(url)
        logger.info("Local service is ready at %s", url)

        outline_download = evidence_directory / "outline-ui.pdf"
        exercise_outline_ui(
            url, source_path, outline_download, evidence_directory, logger
        )
        validate_outline_download(outline_download, source_bytes, logger)

        exercise_api_regressions(
            url,
            source_path,
            source_bytes,
            merge_path,
            merge_bytes,
            evidence_directory,
            logger,
        )

        actual_source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        assert actual_source_hash == source_hash, (source_hash, actual_source_hash)
        logger.info("Source fixture SHA256 remains unchanged: %s", source_hash)
        logger.info("All clickable outline smoke checks passed")
    except Exception:
        logger.exception(
            "Smoke check failed. Evidence remains at %s", evidence_directory
        )
        raise
    finally:
        stop_service(process, server_log_thread)
        for handler in logger.handlers:
            handler.flush()


if __name__ == "__main__":
    main()
