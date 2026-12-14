#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"

exec python3 - "${repo_root}" <<'PY'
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
from pypdf import PdfReader

try:
    from playwright.sync_api import sync_playwright
except ImportError as error:
    raise SystemExit(
        "This browser smoke test requires Playwright. Install it with "
        "'python -m pip install playwright'."
    ) from error


ROOT = Path(sys.argv[1])
CHAPTER_TITLE = "第一章：使用指南"
CHILD_TITLE = "安装与配置"


def create_fixture(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, 6):
            page = document.new_page(width=595, height=842)
            page.insert_text(
                (72, 100), f"PDFQUAY-SYNTHETIC-PAGE-{page_number:02d}", fontsize=18
            )
            page.draw_rect(
                (72, 140, 260, 220),
                color=(0.1, 0.4, 0.8),
                fill=(0.85, 0.92, 1),
            )
        document.set_toc([[1, "原有书签：封面", 1]])
        document.save(path)


def start_server(environment: dict[str, str]) -> tuple[subprocess.Popen[bytes], str]:
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pdfquay",
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            "0",
        ],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if process.stdout is None:
        raise RuntimeError("Could not capture the local service output.")

    deadline = time.monotonic() + 15
    output = ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.25)
        if ready:
            output += os.read(process.stdout.fileno(), 4096).decode(errors="replace")
            match = re.search(r"http://127\.0\.0\.1:(\d+)", output)
            if match:
                return process, match.group(0)
        if process.poll() is not None:
            break

    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    raise RuntimeError(f"The local service did not start. Output:\n{output}")


def stop_server(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if process.stdout:
        process.stdout.close()


def assert_export(output_path: Path, source_bytes: bytes) -> None:
    reader = PdfReader(str(output_path))
    assert len(reader.pages) == 5, f"expected 5 pages, got {len(reader.pages)}"

    rows: list[tuple[int, str, int]] = []

    def visit_outline(items: list[object], depth: int = 0) -> None:
        for item in items:
            if isinstance(item, list):
                visit_outline(item, depth + 1)
            else:
                rows.append(
                    (
                        depth,
                        item.title,
                        reader.get_destination_page_number(item) + 1,
                    )
                )

    visit_outline(reader.outline)
    expected_outline = [
        (0, "原有书签：封面", 1),
        (0, CHAPTER_TITLE, 2),
        (1, CHILD_TITLE, 4),
    ]
    assert rows == expected_outline, f"unexpected outline: {rows!r}"

    for page_number, page in enumerate(reader.pages, start=1):
        expected_text = f"PDFQUAY-SYNTHETIC-PAGE-{page_number:02d}"
        assert expected_text in (page.extract_text() or ""), (
            f"page {page_number} did not retain its synthetic body text"
        )


def main() -> None:
    temporary_base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    temporary_base.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-bookmark-smoke-", dir=temporary_base
    ) as temporary:
        workdir = Path(temporary)
        source = workdir / "synthetic-redacted-fixture.pdf"
        output = workdir / "bookmarked-output.pdf"
        server_temp = workdir / "server-tmp"
        server_temp.mkdir()

        create_fixture(source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).digest()

        environment = os.environ.copy()
        environment["TMPDIR"] = str(server_temp)
        environment["PYTHONUNBUFFERED"] = "1"
        process, url = start_server(environment)
        try:
            with sync_playwright() as playwright:
                try:
                    browser = playwright.chromium.launch(headless=True)
                except Exception as error:
                    raise RuntimeError(
                        "Could not launch Chromium for the browser smoke test. "
                        "Install it with 'python -m playwright install chromium'."
                    ) from error

                try:
                    page = browser.new_page(accept_downloads=True)
                    page.set_default_timeout(15_000)
                    console_errors: list[str] = []
                    page_errors: list[str] = []
                    http_errors: list[str] = []
                    http_failures: list[str] = []
                    page.on(
                        "console",
                        lambda message: console_errors.append(message.text)
                        if message.type == "error"
                        else None,
                    )
                    page.on("pageerror", lambda error: page_errors.append(str(error)))
                    page.on(
                        "response",
                        lambda response: (
                            http_errors.append(f"{response.status} {response.url}")
                            if response.status >= 500
                            else http_failures.append(
                                f"{response.status} {response.url}: "
                                f"{response.text()}"
                            )
                            if response.status >= 400
                            else None
                        ),
                    )
                    page.goto(url, wait_until="networkidle")
                    assert page.title() == "PDF 页码与章节书签 · pdfquay"

                    page.locator("#file-input").set_input_files(str(source))
                    page.get_by_text("5 页", exact=True).wait_for()
                    page.locator(".preview-image").wait_for()
                    page.locator('.tool-tab[data-tool="outline"]').click()
                    page.locator(
                        'button[data-action="jump"][data-path="0"]'
                    ).wait_for()
                    page.locator("#add-outline-root").click()

                    page.locator('#next').click()
                    page.locator("#page-label").wait_for()
                    page.wait_for_function(
                        "document.querySelector('#page-label').textContent.includes('文件第 2 页')"
                    )
                    page.locator('input[data-edit="title"]').nth(1).fill(CHAPTER_TITLE)
                    page.locator('input[data-edit="title"]').nth(1).press("Tab")
                    page.locator('input[data-edit="page"]').nth(1).fill("2")
                    page.locator('input[data-edit="page"]').nth(1).press("Tab")
                    page.locator(
                        'button[data-action="jump"][data-path="1"]'
                    ).click()
                    page.wait_for_function(
                        "document.querySelector('#page-label').textContent.includes('文件第 2 页')"
                    )

                    page.locator("#next").click()
                    page.locator("#next").click()
                    page.wait_for_function(
                        "document.querySelector('#page-label').textContent.includes('文件第 4 页')"
                    )
                    page.locator(
                        'button[data-action="add-child"][data-path="1"]'
                    ).click()
                    page.locator('input[data-edit="title"]').nth(2).fill(CHILD_TITLE)
                    page.locator('input[data-edit="title"]').nth(2).press("Tab")
                    page.locator('input[data-edit="page"]').nth(2).fill("4")
                    page.locator('input[data-edit="page"]').nth(2).press("Tab")
                    page.locator(
                        'button[data-action="jump"][data-path="1.0"]'
                    ).click()
                    page.wait_for_function(
                        "document.querySelector('#page-label').textContent.includes('文件第 4 页')"
                    )

                    try:
                        with page.expect_download(timeout=30_000) as download_info:
                            page.locator("#save-outline").click()
                    except Exception as error:
                        raise AssertionError(
                            "bookmark export did not download; "
                            f"status={page.locator('#status').inner_text()!r}, "
                            f"HTTP failures={http_failures!r}, "
                            f"outline={page.locator('#outline-list').inner_text()!r}, "
                            f"console errors={console_errors!r}, "
                            f"page errors={page_errors!r}"
                        ) from error
                    download_info.value.save_as(str(output))
                    assert output.is_file() and output.stat().st_size > 0
                    assert not console_errors, f"browser console errors: {console_errors}"
                    assert not page_errors, f"browser page errors: {page_errors}"
                    assert not http_errors, f"HTTP 5xx responses: {http_errors}"
                finally:
                    browser.close()
        finally:
            stop_server(process)

        assert_export(output, source_bytes)
        assert source.read_bytes() == source_bytes, "the source PDF bytes changed"
        assert hashlib.sha256(source.read_bytes()).digest() == source_hash

    print("PDFQuay real-browser bookmark smoke test passed")


if __name__ == "__main__":
    main()
PY
