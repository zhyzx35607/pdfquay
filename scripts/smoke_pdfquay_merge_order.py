"""Verify whole-file merge ordering and removal in a real browser."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import pymupdf
from playwright.sync_api import Playwright, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
SOURCES = {
    "A": {
        "filename": "source-a.pdf",
        "pages": ((300, 500, 90), (420, 360, 270)),
    },
    "B": {
        "filename": "source-b.pdf",
        "pages": ((380, 640, 180), (540, 400, 0)),
    },
    "C": {
        "filename": "source-c.pdf",
        "pages": ((460, 690, 270), (700, 480, 90)),
    },
}
FULL_ORDER = [
    ("C", 1),
    ("C", 2),
    ("A", 1),
    ("A", 2),
    ("B", 1),
    ("B", 2),
]
AFTER_REMOVAL_ORDER = [("C", 1), ("C", 2), ("A", 1), ("A", 2)]
EXPECTED_DOWNLOAD_FILENAME = "已合并_合并文档.pdf"
MARKER_PREFIX = "PDFQUAY-MERGE-UPLOAD-ORDER"


def create_pdf(path: Path, marker: str) -> None:
    with pymupdf.open() as document:
        for page_number, (width, height, rotation) in enumerate(
            SOURCES[marker]["pages"], start=1
        ):
            page = document.new_page(width=width, height=height)
            page.insert_text(
                (72, 72),
                f"{MARKER_PREFIX}-{marker}-{page_number}",
                fontsize=18,
            )
            page.set_rotation(rotation)
        document.save(path)


def browser_launch_options(playwright: Playwright) -> dict[str, object]:
    def executables(root: Path) -> list[Path]:
        if root.is_file():
            return [root]
        if not root.is_dir():
            return []
        candidates = [
            *root.glob("chromium-*/chrome-linux64/chrome"),
            *root.glob("chromium-*/chrome-linux/chrome"),
            *root.glob("chromium-*/chrome-linux64/headless_shell"),
            *root.glob(
                "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"
            ),
        ]
        candidates = [path for path in candidates if path.is_file()]
        return sorted(
            candidates,
            key=lambda path: next(
                (
                    int(match.group(1))
                    for parent in path.parents
                    if (match := re.search(r"-(\d+)$", parent.name))
                ),
                -1,
            ),
        )

    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured and configured != "0":
        candidates = executables(Path(configured).expanduser())
        if not candidates:
            raise AssertionError(
                f"PLAYWRIGHT_BROWSERS_PATH 指定的位置没有预装 Chromium：{configured}"
            )
        return {"headless": True, "executable_path": str(candidates[-1])}

    package_executable = Path(playwright.chromium.executable_path)
    if package_executable.is_file():
        return {"headless": True, "executable_path": str(package_executable)}

    browser_cache = (
        Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        / "ms-playwright"
    )
    candidates = executables(browser_cache)
    if not candidates:
        raise AssertionError(f"找不到预装的 Chromium：{browser_cache}")
    return {"headless": True, "executable_path": str(candidates[-1])}


def start_server(server_log: Path, environment: dict[str, str]) -> tuple[subprocess.Popen[bytes], str]:
    with server_log.open("wb") as output:
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
        )

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        text = server_log.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"http://127\.0\.0\.1:\d+", text)
        if match:
            return process, match.group(0)
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise AssertionError(
        "本机服务未能报告监听地址 "
        f"(退出状态：{process.poll()}): {server_log.read_text(encoding='utf-8', errors='replace')}"
    )


def stop_server(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def wait_for_file_order(page: Any, markers: list[str], page_count: int) -> None:
    page.wait_for_function(
        """({expectedNames, expectedPages}) => {
          const names = [...document.querySelectorAll('#merge-files .merge-file-row')]
            .map(row => row.querySelector('.merge-file-copy strong')?.textContent);
          const summary = document.querySelector('#merge-summary')?.textContent || '';
          return names.length === expectedNames.length
            && names.every((name, index) => name === expectedNames[index])
            && summary.includes(`输出 ${expectedPages} 页`)
            && !document.querySelector('#download-merged')?.disabled;
        }""",
        arg={
            "expectedNames": [SOURCES[marker]["filename"] for marker in markers],
            "expectedPages": page_count,
        },
    )


def page_markers_and_geometry(path: Path) -> tuple[list[tuple[str, int]], list[tuple[float, float, int]]]:
    reader = PdfReader(path)
    markers: list[tuple[str, int]] = []
    geometry: list[tuple[float, float, int]] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(rf"{MARKER_PREFIX}-([ABC])-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append((matches[0][0], int(matches[0][1])))
        geometry.append(
            (
                float(page.mediabox.width),
                float(page.mediabox.height),
                int(page.get("/Rotate", 0)) % 360,
            )
        )
    return markers, geometry


def expected_geometry(
    expected_order: list[tuple[str, int]],
) -> list[tuple[float, float, int]]:
    return [
        tuple(float(value) for value in SOURCES[marker]["pages"][page_number - 1])
        for marker, page_number in expected_order
    ]


def run_browser_flow(url: str, source_paths: dict[str, Path], evidence: Path) -> dict[str, Any]:
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []
    full_download_path = evidence / "merged-all-files.pdf"
    removal_download_path = evidence / "merged-after-removal.pdf"
    full_screenshot_path = evidence / "merge-order-all-files.png"
    removal_screenshot_path = evidence / "merge-order-after-removal.png"
    browser_executable = ""

    with sync_playwright() as playwright:
        options = browser_launch_options(playwright)
        browser_executable = str(options.get("executable_path", playwright.chromium.executable_path))
        browser = playwright.chromium.launch(**options)
        try:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.set_viewport_size({"width": 1280, "height": 1100})
            page.set_default_timeout(15_000)
            page.on(
                "console",
                lambda message: console_errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.on(
                "response",
                lambda response: http_errors.append(f"{response.status} {response.url}")
                if response.status >= 400
                else None,
            )

            page.goto(url, wait_until="networkidle")
            page.locator(".tool-tab[data-tool='merge']").click()
            assert page.locator("#merge-order-mode").input_value() == "files"
            assert page.locator("#merge-page-organizer").is_hidden()
            page.wait_for_function(
                "document.querySelector('#file-input')?.multiple === true"
            )
            page.locator("#file-input").set_input_files(
                [str(source_paths[marker]) for marker in ("A", "B", "C")]
            )
            wait_for_file_order(page, ["A", "B", "C"], 6)

            rows = page.locator("#merge-files .merge-file-row")
            assert [
                row.locator(".merge-file-copy strong").inner_text() for row in rows.all()
            ] == [SOURCES[marker]["filename"] for marker in ("A", "B", "C")]
            assert all("2 页" in row.locator(".merge-file-copy small").inner_text() for row in rows.all())

            page.locator("#merge-files").evaluate("element => { element.scrollTop = element.scrollHeight; }")
            rows.nth(1).drag_to(
                rows.nth(2),
                source_position={"x": 130, "y": 33},
                target_position={"x": 130, "y": 58},
            )
            wait_for_file_order(page, ["A", "C", "B"], 6)
            page.locator("#merge-files .merge-file-row").nth(1).locator(
                "button[data-merge-action='up']"
            ).click()
            wait_for_file_order(page, ["C", "A", "B"], 6)
            page.locator("#merge-files .merge-file-row").nth(0).locator(
                "button[data-merge-action='down']"
            ).click()
            wait_for_file_order(page, ["A", "C", "B"], 6)
            page.locator("#merge-files .merge-file-row").nth(0).locator(
                "button[data-merge-action='down']"
            ).click()
            wait_for_file_order(page, ["C", "A", "B"], 6)
            assert page.locator("#merge-page-organizer").is_hidden()
            assert "源页面 6 页，输出 6 页" in page.locator("#merge-summary").inner_text()
            page.screenshot(path=str(full_screenshot_path), full_page=True)

            with page.expect_download(timeout=15_000) as full_pending_download:
                page.locator("#download-merged").click()
            full_download = full_pending_download.value
            assert full_download.suggested_filename == EXPECTED_DOWNLOAD_FILENAME
            full_download.save_as(str(full_download_path))
            page.wait_for_function(
                "document.querySelector('#status')?.textContent.startsWith('已下载合并后的 PDF')"
            )

            page.locator("#merge-files .merge-file-row").nth(2).locator(
                "button[data-merge-action='remove']"
            ).click()
            wait_for_file_order(page, ["C", "A"], 4)
            assert "源页面 4 页，输出 4 页" in page.locator("#merge-summary").inner_text()
            page.screenshot(path=str(removal_screenshot_path), full_page=True)

            with page.expect_download(timeout=15_000) as pending_download:
                page.locator("#download-merged").click()
            download = pending_download.value
            assert download.suggested_filename == EXPECTED_DOWNLOAD_FILENAME
            download.save_as(str(removal_download_path))
            page.wait_for_function(
                "document.querySelector('#status')?.textContent.startsWith('已下载合并后的 PDF')"
            )
            context.close()
        finally:
            browser.close()

    assert not console_errors, f"浏览器 console.error: {console_errors}"
    assert not page_errors, f"浏览器 pageerror: {page_errors}"
    assert not http_errors, f"浏览器收到 HTTP 错误: {http_errors}"

    full_markers, full_geometry = page_markers_and_geometry(full_download_path)
    assert full_markers == FULL_ORDER, f"完整合并 PDF 页面顺序错误：{full_markers}"
    assert len(full_markers) == 6, f"完整合并 PDF 页数错误：{len(full_markers)}"
    for index, (actual, expected) in enumerate(
        zip(full_geometry, expected_geometry(FULL_ORDER), strict=True), start=1
    ):
        assert abs(actual[0] - expected[0]) < 0.01, (index, actual, expected)
        assert abs(actual[1] - expected[1]) < 0.01, (index, actual, expected)
        assert actual[2] == expected[2], (index, actual, expected)

    markers, geometry = page_markers_and_geometry(removal_download_path)
    assert markers == AFTER_REMOVAL_ORDER, f"删除文件后的 PDF 页面顺序错误：{markers}"
    assert len(markers) == 4, f"删除文件后的 PDF 页数错误：{len(markers)}"
    assert all(marker != "B" for marker, _page_number in markers), markers
    for index, (actual, expected) in enumerate(
        zip(geometry, expected_geometry(AFTER_REMOVAL_ORDER), strict=True), start=1
    ):
        assert abs(actual[0] - expected[0]) < 0.01, (index, actual, expected)
        assert abs(actual[1] - expected[1]) < 0.01, (index, actual, expected)
        assert actual[2] == expected[2], (index, actual, expected)

    return {
        "browser_executable": browser_executable,
        "screenshots": [str(full_screenshot_path), str(removal_screenshot_path)],
        "full_download": str(full_download_path),
        "download_after_removal": str(removal_download_path),
        "suggested_filename": download.suggested_filename,
        "verified_full_order": full_markers,
        "verified_full_page_count": len(full_markers),
        "verified_full_geometry": full_geometry,
        "verified_markers": markers,
        "verified_page_count": len(markers),
        "verified_geometry": geometry,
        "source_b_markers_absent": True,
        "file_drag_order_verified": ["A", "C", "B"],
        "file_button_orders_verified": [["C", "A", "B"], ["A", "C", "B"], ["C", "A", "B"]],
        "console_errors": console_errors,
        "page_errors": page_errors,
        "http_errors": http_errors,
    }


def main() -> None:
    temp_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).expanduser().resolve()
    temp_root.mkdir(parents=True, exist_ok=True)
    configured_evidence = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    if configured_evidence:
        evidence = Path(configured_evidence).expanduser().resolve()
        evidence.mkdir(parents=True, exist_ok=True)
    else:
        evidence = Path(tempfile.mkdtemp(prefix="pdfquay-merge-upload-order-", dir=temp_root))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        handlers=[
            logging.FileHandler(evidence / "run.log", mode="w", encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    runtime_temp = evidence / "runtime-temp"
    runtime_temp.mkdir()
    source_paths = {
        marker: evidence / str(details["filename"])
        for marker, details in SOURCES.items()
    }
    source_hashes: dict[str, str] = {}
    for marker, path in source_paths.items():
        create_pdf(path, marker)
        source_hashes[marker] = hashlib.sha256(path.read_bytes()).hexdigest()

    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["TMPDIR"] = str(runtime_temp)
    server_log = evidence / "server.log"
    process: subprocess.Popen[bytes] | None = None
    verification: dict[str, Any] = {
        "evidence_directory": str(evidence),
        "source_files": {marker: str(path) for marker, path in source_paths.items()},
        "source_sha256_before": source_hashes,
    }
    failure: BaseException | None = None

    try:
        assert not any(runtime_temp.iterdir()), f"运行临时目录不为空：{runtime_temp}"
        process, url = start_server(server_log, environment)
        verification["server_url"] = url
        logging.info("本地服务：%s", url)
        verification["browser_flow"] = run_browser_flow(url, source_paths, evidence)
        source_hashes_after = {
            marker: hashlib.sha256(path.read_bytes()).hexdigest()
            for marker, path in source_paths.items()
        }
        assert source_hashes_after == source_hashes, "源文件字节发生变化"
        verification["source_sha256_after"] = source_hashes_after
        verification["source_hashes_unchanged"] = True
    except BaseException as error:
        failure = error
        logging.exception("验收失败")
    finally:
        if process is not None:
            stop_server(process)
        leftovers = sorted(path.name for path in runtime_temp.iterdir())
        verification["runtime_temp_leftovers"] = leftovers
        if leftovers and failure is None:
            failure = AssertionError(f"运行临时文件未清理：{leftovers}")
        verification["result"] = "passed" if failure is None else "failed"
        if failure is not None:
            verification["failure"] = str(failure)
        (evidence / "verification.json").write_text(
            json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        logging.info("证据目录：%s", evidence)

    if failure is not None:
        raise failure
    logging.info(
        "通过：python scripts/smoke_pdfquay_merge_order.py — whole-file reorder/remove, "
        "file drag/button reorder, both downloads, dimensions, rotations, and source hashes verified"
    )


if __name__ == "__main__":
    main()
