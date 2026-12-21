"""通过真实本地 Chromium 网页验收选定页面提取。"""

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
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
SELECTIONS = (("1,3-5", [1, 3, 4, 5]), ("4,1-2", [4, 1, 2]))


def browser_executable(playwright: Any) -> Path:
    expected = Path(playwright.chromium.executable_path)
    browser_directory = next(
        (parent for parent in expected.parents if re.fullmatch(r"chromium-\d+", parent.name)),
        None,
    )
    cache = browser_directory.parent if browser_directory else Path(
        os.environ.get("PLAYWRIGHT_BROWSERS_PATH", Path.home() / ".cache/ms-playwright")
    ).expanduser()
    revision = browser_directory.name.rsplit("-", 1)[-1] if browser_directory else ""
    shells = sorted(
        [
            *cache.glob("chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"),
            *cache.glob("chromium_headless_shell-*/chrome-linux/headless_shell"),
        ],
        key=lambda candidate: (
            candidate.parents[1].name.endswith(f"-{revision}"),
            int(candidate.parents[1].name.rsplit("-", 1)[-1]),
        ),
        reverse=True,
    )
    candidates = [*shells, expected, *sorted(cache.glob("chromium-*/chrome-linux*/chrome"), reverse=True)]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise AssertionError(f"未找到可复用的 Chromium：{cache}；本验收禁止下载或安装浏览器")


def assert_pdf(path: Path, expected_pages: list[int]) -> list[int]:
    reader = PdfReader(path)
    assert len(reader.pages) == len(expected_pages), f"PDF 页数不符：{path}"
    markers = []
    for source_page in reader.pages:
        found = re.findall(r"\bPAGE-(\d+)\b", source_page.extract_text() or "")
        assert len(found) == 1, f"页面标识不唯一：{path}，{found}"
        markers.append(int(found[0]))
    assert markers == expected_pages, f"PDF 页序不符：{markers}，预期 {expected_pages}"
    return markers


def source_preview_hashes(source: Path) -> dict[int, str]:
    with pymupdf.open(source) as document:
        return {
            page_number: hashlib.sha256(source_page.get_pixmap(
                matrix=pymupdf.Matrix(
                    min(1200 / source_page.rect.width, 1200 / source_page.rect.height),
                    min(1200 / source_page.rect.width, 1200 / source_page.rect.height),
                ), alpha=False,
            ).tobytes("png")).hexdigest()
            for page_number, source_page in enumerate(document, start=1)
        }


def verify_previews(
    page: Page, pages: list[int], hashes: dict[int, str], evidence: Path, selection: int,
) -> list[dict[str, Any]]:
    checks = []
    for direction, output_pages in (
        ("next", range(1, len(pages) + 1)), ("prev", range(len(pages) - 1, 0, -1)),
    ):
        for output_page in output_pages:
            if direction == "prev" or output_page > 1:
                page.locator(f"#{direction}").click()
            source_page = pages[output_page - 1]
            label = f"输出第 {output_page} 页（原 PDF 第 {source_page} 页），共 {len(pages)} 页"
            image_alt = f"输出第 {output_page} 页，原 PDF 第 {source_page} 页预览"
            page.wait_for_function(
                "expected => { const image = document.querySelector('img.preview-image'); "
                "return document.querySelector('#page-label').textContent === expected.label "
                "&& image && image.alt === expected.alt && image.complete && image.naturalWidth > 0; }",
                arg={"label": label, "alt": image_alt},
            )
            image = bytes(page.locator("img.preview-image").evaluate(
                "async image => Array.from(new Uint8Array("
                "await (await fetch(image.currentSrc)).arrayBuffer()))"
            ))
            image_hash = hashlib.sha256(image).hexdigest()
            assert image_hash == hashes[source_page], f"实际预览图与原 PDF 第 {source_page} 页不符"
            assert page.locator("#prev").is_disabled() == (output_page == 1)
            assert page.locator("#next").is_disabled() == (output_page == len(pages))
            image_path = evidence / f"selection-{selection}-output-{output_page}-source-{source_page}.png"
            image_path.write_bytes(image)
            checks.append({
                "output_page": output_page, "source_page": source_page, "direction": direction,
                "label": label, "image_alt": image_alt, "image_sha256": image_hash,
                "matches_source_page_image": True, "image": str(image_path),
            })
    return checks


def verify_browser(
    url: str, source: Path, source_hash: str, evidence: Path, verification: dict[str, Any],
) -> None:
    hashes = source_preview_hashes(source)
    events: list[dict[str, Any]] = []
    with (evidence / "browser-events.jsonl").open("w", encoding="utf-8") as browser_log:
        def record(event_type: str, **fields: Any) -> None:
            event = {"type": event_type, **fields}
            events.append(event)
            browser_log.write(json.dumps(event, ensure_ascii=False) + "\n")
            browser_log.flush()

        with sync_playwright() as playwright:
            executable = browser_executable(playwright)
            verification["browser_executable"] = str(executable)
            logging.info("复用预装 Chromium：%s", executable)
            browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
            try:
                page = browser.new_page(accept_downloads=True)
                page.on("console", lambda message: record("console", level=message.type, text=message.text))
                page.on("pageerror", lambda error: record("pageerror", text=str(error)))
                page.on("request", lambda request: record("request", method=request.method, url=request.url))
                page.on("response", lambda response: record("response", status=response.status, url=response.url))
                page.on("download", lambda download: record("download", filename=download.suggested_filename))
                page.goto(url, wait_until="networkidle")
                page.locator(".tool-tab[data-tool='extract']").click()
                page.locator("#file-input").set_input_files(source)
                page.wait_for_function(
                    "document.querySelector('#extract-source-count').textContent.includes('5 页')"
                )
                verification["downloads"] = []
                for selection, (ranges, pages) in enumerate(SELECTIONS, start=1):
                    page.locator("#extract-ranges").fill(ranges)
                    labels = [
                        f"输出第 {output_page} 页，原 PDF 第 {source_page} 页"
                        for output_page, source_page in enumerate(pages, start=1)
                    ]
                    page.wait_for_function(
                        "expected => Array.from(document.querySelectorAll('#extract-page-list li'))"
                        ".map(item => item.textContent).join('\\n') === expected.join('\\n')",
                        arg=labels,
                    )
                    page_count = page.locator("#page-count").inner_text()
                    assert page_count == f"{len(pages)} 个输出页面", page_count
                    assert page.locator("#download-extracted").is_enabled()
                    previews = verify_previews(page, pages, hashes, evidence, selection)
                    screenshot = evidence / f"selection-{selection}.png"
                    page.screenshot(path=str(screenshot), full_page=True)
                    logging.info("下载前核验：%s → %s；%s；%s 次前后翻页预览匹配", ranges, pages, page_count, len(previews))
                    destination = evidence / f"extract-{selection}.pdf"
                    with page.expect_download() as pending_download:
                        page.locator("#download-extracted").click()
                    download = pending_download.value
                    download.save_as(str(destination))
                    page.wait_for_function(
                        "document.querySelector('#status').textContent.includes('已下载提取后的 PDF')"
                    )
                    markers = assert_pdf(destination, pages)
                    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash, "源文件被修改"
                    verification["downloads"].append({
                        "range": ranges, "expected_pages": pages, "ui_labels": labels,
                        "ui_page_count": page_count, "preview_checks": previews,
                        "screenshot": str(screenshot), "download": str(destination),
                        "suggested_filename": download.suggested_filename,
                        "verified_markers": markers, "verified_page_count": len(markers),
                        "source_sha256_unchanged": source_hash,
                    })
                    logging.info("下载核验通过：%s；PAGE 标识 %s；源文件 SHA-256 不变", destination, markers)

                console_errors = [event for event in events if event["type"] == "console" and event["level"] == "error"]
                page_errors = [event for event in events if event["type"] == "pageerror"]
                http_errors = [event for event in events if event["type"] == "response" and event["status"] >= 400]
                verification["successful_flow_errors"] = {
                    "console_errors": console_errors, "page_errors": page_errors, "http_errors": http_errors,
                }
                assert console_errors == [], f"成功流程出现控制台错误：{console_errors}"
                assert page_errors == [], f"成功流程出现页面异常：{page_errors}"
                assert http_errors == [], f"成功流程出现 HTTP 错误：{http_errors}"
                assert len([event for event in events if event["type"] == "download"]) == 2
                assert len([event for event in events if event["type"] == "request" and event["url"].endswith("/api/extract/download")]) == 2

                verification["invalid_inputs"] = []
                for ranges, fragment in (("6", "超出 PDF 的总页数 5"), ("nonsense", "无效的页码范围")):
                    start = len(events)
                    page.locator("#extract-ranges").fill(ranges)
                    page.wait_for_function(
                        "expected => document.querySelector('#extract-range-error').textContent.includes(expected)",
                        arg=fragment,
                    )
                    error_text = page.locator("#extract-range-error").inner_text().strip()
                    assert page.locator("#download-extracted").is_disabled()
                    button = page.locator("#download-extracted").bounding_box()
                    assert button is not None, "禁用的下载按钮不可见"
                    page.mouse.click(button["x"] + button["width"] / 2, button["y"] + button["height"] / 2)
                    page.wait_for_timeout(250)
                    screenshot = evidence / f"invalid-{ranges}.png"
                    page.screenshot(path=str(screenshot), full_page=True)
                    phase_events = events[start:]
                    failures = [event for event in phase_events if event["type"] == "response" and event["status"] >= 400]
                    errors = [event for event in phase_events if event["type"] == "console" and event["level"] == "error"]
                    assert len(failures) == 1 and failures[0]["status"] == 400 and failures[0]["url"].endswith("/api/extract/info"), failures
                    expected_console_errors = [
                        event for event in errors
                        if "failed to load resource" in event["text"].lower() and "400" in event["text"]
                    ]
                    unexpected_console_errors = [event for event in errors if event not in expected_console_errors]
                    assert len(expected_console_errors) <= 1 and not unexpected_console_errors, errors
                    assert not any(event["type"] in {"download", "pageerror"} for event in phase_events), phase_events
                    assert not any(event["type"] == "request" and event["url"].endswith("/api/extract/download") for event in phase_events), phase_events
                    verification["invalid_inputs"].append({
                        "range": ranges, "error": error_text, "download_button_disabled": True,
                        "download_events": 0, "download_requests": 0, "screenshot": str(screenshot),
                        "expected_http_errors": failures, "expected_console_errors": expected_console_errors,
                    })
                    logging.info("非法输入 %s：%s；下载已禁用且未产生请求或下载", ranges, error_text)
            finally:
                browser.close()


def main() -> None:
    temp_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).expanduser().resolve()
    temp_root.mkdir(parents=True, exist_ok=True)
    configured = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    evidence = Path(configured).expanduser().resolve() if configured else Path(
        tempfile.mkdtemp(prefix="pdfquay-extract-selected-pages-", dir=temp_root)
    )
    evidence.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.FileHandler(evidence / "run.log", mode="w", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ])
    runtime_temp = evidence / "runtime-temp"
    runtime_temp.mkdir(exist_ok=True)
    source = evidence / "five-page-source.pdf"
    server_log = evidence / "server.log"
    verification: dict[str, Any] = {"evidence_directory": str(evidence), "source": str(source)}
    process = None
    failure = None
    original_tmpdir = os.environ.get("TMPDIR")
    os.environ["TMPDIR"] = str(runtime_temp)
    logging.info("证据目录：%s", evidence)
    try:
        assert not any(runtime_temp.iterdir()), f"运行临时目录不为空：{runtime_temp}"
        fixture = subprocess.run(
            [sys.executable, str(ROOT / "examples/page_extract/generate_sample.py"), str(source)],
            cwd=ROOT, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        logging.info("%s", fixture.stdout.strip())
        assert_pdf(source, [1, 2, 3, 4, 5])
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        verification["source_sha256_before"] = source_hash
        environment = os.environ.copy()
        environment["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), environment.get("PYTHONPATH", ""))))
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        with server_log.open("wb") as output:
            process = subprocess.Popen(
                [sys.executable, "-m", "pdfquay", "serve", "--host", "127.0.0.1", "--port", "0"],
                cwd=ROOT, env=environment, stdout=output, stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                match = re.search(r"http://127\.0\.0\.1:\d+", server_log.read_text(encoding="utf-8", errors="replace"))
                if match or process.poll() is not None:
                    break
                time.sleep(0.1)
            assert match, f"本地服务未启动，详见 {server_log}"
            verification["server_url"] = match.group(0)
            logging.info("已启动本地服务：%s", match.group(0))
            verify_browser(match.group(0), source, source_hash, evidence, verification)
        verification["source_sha256_after"] = hashlib.sha256(source.read_bytes()).hexdigest()
        assert verification["source_sha256_after"] == source_hash, "源文件被修改"
        verification["source_hash_unchanged"] = True
    except BaseException as error:
        failure = error
        logging.exception("验收失败")
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        leftovers = sorted(path.name for path in runtime_temp.iterdir())
        verification["runtime_temp_empty"] = not leftovers
        verification["runtime_temp_leftovers"] = leftovers
        if leftovers and failure is None:
            failure = AssertionError(f"运行临时文件未清理：{leftovers}")
            logging.error("%s", failure)
        verification["result"] = "passed" if failure is None else "failed"
        if failure is not None:
            verification["failure"] = str(failure)
        (evidence / "verification.json").write_text(
            json.dumps(verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        if original_tmpdir is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = original_tmpdir
        logging.info("本地服务已停止；运行临时目录%s", "为空" if not leftovers else f"仍有残留：{leftovers}")
        logging.info("证据目录：%s", evidence)
    if failure is not None:
        raise failure
    logging.info("通过：PDFQuay 选定页面提取真实浏览器验收")


if __name__ == "__main__":
    main()
