"""通过真实 Chromium 网页验收中文 PDF 的指定页面旋转与下载。"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

from smoke_pdf_rotate_selected_pages import read_server_url, stop_server, write_json
from smoke_pdfquay_extract_pages import browser_executable


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROTATIONS = [0, 90, 0, 90, 0]
CASES = [("1,3-5", (1, 3, 4, 5), angle) for angle in (90, 180, 270)] + [
    ("2", (2,), 90),
]


def verify_pdf(source: Path, output: Path, selected: tuple[int, ...], angle: int) -> list[dict[str, Any]]:
    source_reader, reader = PdfReader(source), PdfReader(output)
    assert len(reader.pages) == len(SOURCE_ROTATIONS), "输出 PDF 页数发生变化"
    checks = []
    for number, (original, page) in enumerate(zip(source_reader.pages, reader.pages), start=1):
        markers = re.findall(r"PDFQUAY-SELECTED-ROTATION-PAGE-(\d+)\b", page.extract_text() or "")
        assert markers == [str(number)], f"第 {number} 页的内容标识或页序错误"
        assert page.extract_text() == original.extract_text(), f"第 {number} 页的文本发生变化"
        assert page.get_contents().get_data() == original.get_contents().get_data(), (
            f"第 {number} 页的内容流发生变化"
        )
        assert tuple(page.mediabox) == tuple(original.mediabox), f"第 {number} 页的页面尺寸发生变化"
        source_rotation = int(original.rotation or 0) % 360
        expected = (source_rotation + (angle if number in selected else 0)) % 360
        actual = int(page.rotation or 0) % 360
        assert actual == expected, f"第 {number} 页的旋转为 {actual}°，预期 {expected}°"
        checks.append({
            "page": number, "text_marker": int(markers[0]), "content_unchanged": True,
            "source_rotation": source_rotation, "selected": number in selected,
            "expected_rotation": expected, "actual_rotation": actual,
        })
    return checks


def verify_browser(url: str, source: Path, evidence: Path, verification: dict[str, Any]) -> None:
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
            logging.info("复用预装 Chromium %s", executable)
            browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
            page = browser.new_page(accept_downloads=True, viewport={"width": 1440, "height": 1000})
            page.on("console", lambda message: record("console", level=message.type, text=message.text))
            page.on("pageerror", lambda error: record("pageerror", text=str(error)))
            page.on("request", lambda request: record("request", method=request.method, url=request.url))
            page.on("response", lambda response: record("response", status=response.status, url=response.url))
            page.on("download", lambda download: record("download", filename=download.suggested_filename))
            try:
                page.goto(url, wait_until="networkidle")
                page.locator(".tool-tab[data-tool='rotate']").click()
                page.locator("#file-input").set_input_files(source)
                ranges = page.locator("#rotate-ranges")
                button = page.locator("#download-rotated")
                error = page.locator("#rotate-range-error")
                expect(ranges).to_be_enabled(timeout=30000)
                verification["invalid_inputs"] = []
                for index, (invalid, message) in enumerate((
                    ("6", "页码须在 1 到 5 之间。"), ("无效", "格式无效"),
                ), start=1):
                    start = len(events)
                    ranges.fill(invalid)
                    expect(error).to_contain_text(message)
                    expect(ranges).to_have_attribute("aria-invalid", "true")
                    expect(button).to_be_disabled()
                    box = button.bounding_box()
                    assert box is not None, "下载按钮不可见"
                    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                    page.wait_for_timeout(250)
                    phase = events[start:]
                    assert not any(event["type"] == "download" for event in phase), "非法输入产生了下载"
                    assert not any(
                        event["type"] == "request" and event["url"].endswith("/api/rotate/download")
                        for event in phase
                    ), "非法输入发送了旋转下载请求"
                    screenshot = evidence / f"invalid-{index}.png"
                    page.screenshot(path=str(screenshot), full_page=True)
                    verification["invalid_inputs"].append({
                        "range": invalid, "error": error.inner_text(), "download_button_disabled": True,
                        "download_events": 0, "download_requests": 0, "screenshot": str(screenshot),
                    })
                    logging.info("非法输入 %s 已显示中文反馈并阻止下载", invalid)

                verification["downloads"] = []
                for index, (selection, selected, angle) in enumerate(CASES, start=1):
                    ranges.fill(selection)
                    page.locator(f'input[name="rotate-angle"][value="{angle}"]').check(force=True)
                    expect(error).to_be_empty()
                    expect(page.locator("#page-count")).to_have_text("5 页")
                    expect(ranges).to_have_attribute("aria-invalid", "false")
                    summary = page.locator("#rotate-summary")
                    expect(summary).to_contain_text(f"{len(selected)} 页")
                    expect(summary).to_contain_text(f"{angle}°")
                    expect(button).to_be_enabled()
                    with page.expect_response(lambda response: response.url.endswith("/api/rotate/download")) as response_event:
                        with page.expect_download() as download_event:
                            button.click()
                    response, download = response_event.value, download_event.value
                    assert response.status == 200, f"旋转请求失败 HTTP {response.status}"
                    assert response.headers["content-type"].startswith("application/pdf")
                    filename = f"已旋转_{source.name}"
                    assert download.suggested_filename == filename, download.suggested_filename
                    disposition = response.headers.get("content-disposition", "")
                    assert filename in unquote(disposition), f"接口下载名未保留中文 {disposition}"
                    output = evidence / f"download-{index}-{angle}.pdf"
                    download.save_as(output)
                    assert download.failure() is None, "浏览器下载失败"
                    expect(page.locator("#status")).to_contain_text("已下载旋转后的 PDF")
                    expect(button).to_be_enabled()
                    screenshot = evidence / f"download-{index}-{angle}.png"
                    page.screenshot(path=str(screenshot), full_page=True)
                    verification["downloads"].append({
                        "range": selection, "selected_pages": list(selected), "angle": angle,
                        "suggested_filename": download.suggested_filename, "content_disposition": disposition,
                        "output": str(output), "screenshot": str(screenshot), "summary": summary.inner_text(),
                        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                        "pages": verify_pdf(source, output, selected, angle),
                    })
                    logging.info("已验证 %s 顺时针 %s° 的下载及全部五页", selection, angle)

                unexpected = [event for event in events if (
                    event["type"] == "pageerror"
                    or (event["type"] == "console" and event["level"] == "error")
                    or (event["type"] == "response" and event["status"] >= 400)
                )]
                assert not unexpected, f"浏览器出现异常 {unexpected}"
                assert sum(event["type"] == "download" for event in events) == len(CASES)
                verification["browser_errors"] = unexpected
            except BaseException:
                try:
                    page.screenshot(path=str(evidence / "failure.png"), full_page=True)
                except Exception:
                    logging.exception("保存失败截图时发生异常")
                raise
            finally:
                browser.close()


def main() -> None:
    temp_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
    temp_root.mkdir(parents=True, exist_ok=True)
    configured = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    evidence = Path(configured).expanduser().resolve() if configured else Path(
        tempfile.mkdtemp(prefix="pdfquay-rotate-pages-", dir=temp_root)
    )
    evidence.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.FileHandler(evidence / "run.log", mode="w", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ])
    source = evidence / "中文旋转样例.pdf"
    runtime_temp = evidence / "runtime-temp"
    runtime_temp.mkdir(exist_ok=True)
    environment = os.environ.copy()
    environment["TMPDIR"] = str(runtime_temp)
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), environment.get("PYTHONPATH", ""))))
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    verification: dict[str, Any] = {"evidence_directory": str(evidence), "source": str(source)}
    process = None
    failure = None
    logging.info("证据目录 %s", evidence)
    try:
        assert not any(runtime_temp.iterdir()), f"运行临时目录不为空 {runtime_temp}"
        generated = subprocess.run(
            [sys.executable, str(ROOT / "examples/page_rotation/generate_sample.py"), str(source)],
            cwd=ROOT, env=environment, check=True, capture_output=True, text=True,
        )
        logging.info("%s", generated.stdout.strip())
        rotations = [int(page.rotation or 0) for page in PdfReader(source).pages]
        assert rotations == SOURCE_ROTATIONS, f"样例未包含预期的既有旋转 {rotations}"
        verification["source_pages"] = verify_pdf(source, source, (), 0)
        verification["source_sha256_before"] = hashlib.sha256(source.read_bytes()).hexdigest()
        server_log = evidence / "server.log"
        with server_log.open("wb") as output:
            process = subprocess.Popen(
                [sys.executable, "-m", "pdfquay", "serve", "--host", "127.0.0.1", "--port", "0"],
                cwd=ROOT, env=environment, stdout=output, stderr=subprocess.STDOUT,
            )
            url = read_server_url(process, server_log)
            verification["server_url"] = url
            logging.info("已启动本地服务 %s", url)
            verify_browser(url, source, evidence, verification)
        verification["source_sha256_after"] = hashlib.sha256(source.read_bytes()).hexdigest()
        assert verification["source_sha256_after"] == verification["source_sha256_before"], "源文件发生变化"
        verification["source_hash_unchanged"] = True
    except BaseException as error:
        failure = error
        logging.exception("验收失败")
    finally:
        verification["server_return_code"] = stop_server(process)
        leftovers = sorted(path.name for path in runtime_temp.iterdir())
        verification["runtime_temp_leftovers"] = leftovers
        if leftovers and failure is None:
            failure = AssertionError(f"运行临时目录存在残留 {leftovers}")
        verification["result"] = "passed" if failure is None else "failed"
        if failure is not None:
            verification["failure"] = str(failure)
        write_json(evidence / "verification.json", verification)
        logging.info("本地服务已停止，证据目录 %s", evidence)
    if failure is not None:
        raise failure
    logging.info("通过 PDFQuay 指定页面旋转真实浏览器验收")


if __name__ == "__main__":
    main()
