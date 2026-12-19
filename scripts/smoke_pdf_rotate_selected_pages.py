"""通过本机网页验证指定 PDF 页面的旋转与下载。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pymupdf
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 5
ROTATED_PAGES = (1, 3, 4, 5)
ROTATION_RANGE = "1,3-5"
ROTATION_ANGLE = 90
SOURCE_ROTATIONS = [0, 90, 0, 90, 0]
EXPECTED_ROTATIONS = [90, 90, 90, 180, 90]
MARKER_PATTERN = re.compile(r"PDFQUAY-SELECTED-ROTATION-PAGE-(\d+)\b")


def write_json(path: Path, content: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72),
                f"PDFQUAY-SELECTED-ROTATION-PAGE-{page_number}",
                fontsize=18,
            )
            if page_number in (2, 4):
                page.set_rotation(90)
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes], log_path: Path) -> str:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        output = log_path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"http://127\.0\.0\.1:(\d+)", output)
        if match:
            return match.group(0)
        if process.poll() is not None:
            break
        time.sleep(0.1)

    output = log_path.read_text(encoding="utf-8", errors="replace")
    raise AssertionError(
        "本机服务未能报告访问地址 "
        f"（退出码：{process.poll()}）：{output[-4000:]}"
    )


def browser_launch_options(playwright: Any) -> dict[str, Any]:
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
        raise AssertionError(f"未在 {browser_cache} 找到预装的 Chromium")
    return {"headless": True, "executable_path": str(cached_executables[-1])}


def rotation_summary_text(page: Page) -> str | None:
    selectors = (
        "#rotate-summary",
        "[data-testid='rotate-summary']",
        "[data-rotate-summary]",
    )
    for selector in selectors:
        summary = page.locator(selector).first
        if summary.count() and summary.is_visible():
            return (summary.inner_text() or "").strip()
    return None


def assert_rotation_summary(summary: str | None) -> None:
    assert summary is not None, "网页未显示旋转页数和角度摘要"
    selected_count = len(ROTATED_PAGES)
    count_pattern = rf"(?<!\d){selected_count}\s*(?:页|个)"
    angle_pattern = rf"(?<!\d){ROTATION_ANGLE}\s*(?:°|度)"
    assert re.search(count_pattern, summary), f"旋转摘要未显示所选页数：{summary}"
    assert re.search(angle_pattern, summary), f"旋转摘要未显示旋转角度：{summary}"


def run_browser_flow(
    url: str,
    source: Path,
    download_path: Path,
    screenshot_path: Path,
    browser_errors: list[str],
) -> dict[str, Any]:
    browser_summary: dict[str, Any] = {}
    browser = None
    context = None
    page = None

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.on(
            "console",
            lambda message: browser_errors.append(f"控制台错误：{message.text}")
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: browser_errors.append(f"页面错误：{error}"))
        page.on(
            "response",
            lambda response: browser_errors.append(
                f"HTTP {response.status}：{response.url}"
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

            ranges = page.locator("#rotate-ranges")
            ranges.fill(str(PAGE_COUNT + 1))
            range_error = (page.locator("#rotate-range-error").inner_text() or "").strip()
            assert range_error == f"页码须在 1 到 {PAGE_COUNT} 之间。", (
                f"越界页码未在原操作位置显示中文说明：{range_error}"
            )
            assert not page.locator("#download-rotated").is_enabled(), (
                "越界页码时旋转下载按钮仍可用"
            )

            ranges.fill("无效")
            range_error = (page.locator("#rotate-range-error").inner_text() or "").strip()
            assert "格式无效" in range_error, (
                f"无法识别的输入未显示中文修正提示：{range_error}"
            )
            assert not page.locator("#download-rotated").is_enabled(), (
                "无法识别页码时旋转下载按钮仍可用"
            )

            ranges.fill(ROTATION_RANGE)
            assert not (page.locator("#rotate-range-error").inner_text() or "").strip(), (
                "有效页码范围仍显示输入错误"
            )
            page_count_text = (page.locator("#page-count").inner_text() or "").strip()
            assert page_count_text == f"{PAGE_COUNT} 页", (
                f"页面计数显示不正确：{page_count_text}"
            )
            selected_angle = page.locator(
                'input[name="rotate-angle"]:checked'
            ).get_attribute("value")
            if selected_angle != str(ROTATION_ANGLE):
                page.locator(
                    f'input[name="rotate-angle"][value="{ROTATION_ANGLE}"]'
                ).check()
                selected_angle = page.locator(
                    'input[name="rotate-angle"]:checked'
                ).get_attribute("value")
            assert selected_angle == str(ROTATION_ANGLE), (
                f"所选旋转角度不正确：{selected_angle}"
            )

            summary = rotation_summary_text(page)
            assert_rotation_summary(summary)
            browser_summary.update(
                {
                    "page_count_text": page_count_text,
                    "page_range": ROTATION_RANGE,
                    "selected_pages": list(ROTATED_PAGES),
                    "selected_page_count": len(ROTATED_PAGES),
                    "selected_angle_degrees": int(selected_angle),
                    "rotation_summary_present": summary is not None,
                    "rotation_summary_text": summary,
                }
            )

            download_button = page.locator("#download-rotated")
            assert download_button.is_enabled(), "旋转后的 PDF 下载按钮未启用"
            with page.expect_download(timeout=30000) as download_event:
                download_button.click()
            download_event.value.save_as(download_path)
            page.wait_for_function(
                "document.querySelector('#status').textContent.includes('已下载旋转后的 PDF')",
                timeout=30000,
            )
            browser_summary["status_text"] = (
                page.locator("#status").inner_text() or ""
            ).strip()
            page.screenshot(path=screenshot_path, full_page=True)
            assert not browser_errors, "浏览器错误或 HTTP 5xx：\n" + "\n".join(
                browser_errors
            )
        finally:
            if page is not None and not screenshot_path.exists():
                try:
                    page.screenshot(path=screenshot_path, full_page=True)
                except Exception:
                    pass
            if context is not None:
                context.close()
            if browser is not None:
                browser.close()

    return browser_summary


def verify_source_fixture(source_path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(source_path)
    assert len(reader.pages) == PAGE_COUNT, f"源 PDF 页数错误：{len(reader.pages)}"

    results = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        matches = MARKER_PATTERN.findall(text)
        marker = int(matches[0]) if len(matches) == 1 else None
        rotation = int(page.rotation or 0)
        expected_rotation = SOURCE_ROTATIONS[page_number - 1]
        passed = marker == page_number and rotation == expected_rotation
        results.append(
            {
                "page": page_number,
                "text_marker": marker,
                "expected_text_marker": page_number,
                "source_rotation_degrees": rotation,
                "expected_source_rotation_degrees": expected_rotation,
                "passed": passed,
            }
        )

    assert all(result["passed"] for result in results), (
        f"源 PDF 页序、文本或预置旋转不符合预期：{results}"
    )
    assert results[1]["source_rotation_degrees"] == 90, "源 PDF 第 2 页未包含预置旋转"
    return results


def page_verification_text(verification: dict[str, Any]) -> str:
    lines = [
        f"输出页数：{verification.get('actual_page_count')} / {PAGE_COUNT}",
        "逐页检查：",
    ]
    for result in verification.get("pages", []):
        lines.append(
            "第 {page} 页：文本标记={text_marker}，源旋转={source_rotation_degrees}°，"
            "预期输出旋转={expected_rotation_degrees}°，实际输出旋转={actual_rotation_degrees}°，{outcome}".format(
                **result,
                outcome="通过" if result.get("passed") else "失败",
            )
        )
    lines.append(f"整体结果：{'通过' if verification.get('passed') else '失败'}")
    return "\n".join(lines) + "\n"


def write_page_verification(evidence: Path, verification: dict[str, Any]) -> None:
    write_json(evidence / "page-verification.json", verification)
    (evidence / "page-verification.txt").write_text(
        page_verification_text(verification), encoding="utf-8"
    )


def verify_output_pdf(
    source_path: Path,
    download_path: Path,
    evidence: Path,
    verification: dict[str, Any],
) -> None:
    source_reader = PdfReader(source_path)
    reader = PdfReader(download_path)
    rendered_document = pymupdf.open(download_path)
    verification["actual_page_count"] = len(reader.pages)
    verification["page_count_passed"] = len(reader.pages) == PAGE_COUNT
    write_page_verification(evidence, verification)
    assert len(reader.pages) == PAGE_COUNT, f"下载 PDF 页数错误：{len(reader.pages)}"

    selected = set(ROTATED_PAGES)
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        matches = MARKER_PATTERN.findall(text)
        marker = int(matches[0]) if len(matches) == 1 else None
        source_rotation = int(source_reader.pages[page_number - 1].rotation or 0)
        expected_rotation = (
            source_rotation + ROTATION_ANGLE if page_number in selected else source_rotation
        ) % 360
        actual_rotation = int(page.rotation or 0)
        rendered_page = rendered_document[page_number - 1]
        pixmap = rendered_page.get_pixmap(matrix=pymupdf.Matrix(0.5, 0.5), alpha=False)
        rendered_path = evidence / f"rendered-page-{page_number}.png"
        pixmap.save(rendered_path)
        rendered_pixels = pixmap.samples
        render_nonblank = bool(rendered_pixels) and min(rendered_pixels) < 240
        expected_size = (
            (792, 612) if expected_rotation in {90, 270} else (612, 792)
        )
        render_size = (round(rendered_page.rect.width), round(rendered_page.rect.height))
        result = {
            "page": page_number,
            "text_marker": marker,
            "expected_text_marker": page_number,
            "source_rotation_degrees": source_rotation,
            "selected_for_rotation": page_number in selected,
            "added_rotation_degrees": ROTATION_ANGLE if page_number in selected else 0,
            "expected_rotation_degrees": expected_rotation,
            "actual_rotation_degrees": actual_rotation,
            "rendered_page_size_points": list(render_size),
            "expected_rendered_page_size_points": list(expected_size),
            "rendered_page_file": rendered_path.name,
            "rendered_nonblank": render_nonblank,
            "passed": marker == page_number and actual_rotation == expected_rotation,
        }
        result["passed"] = (
            result["passed"]
            and render_size == expected_size
            and render_nonblank
        )
        verification["pages"].append(result)
        write_page_verification(evidence, verification)
        assert result["passed"], f"下载 PDF 第 {page_number} 页校验失败：{result}"

    rendered_document.close()
    verification["passed"] = True
    write_page_verification(evidence, verification)


def stop_server(process: subprocess.Popen[bytes] | None) -> int | None:
    if process is None:
        return None
    if process.poll() is None:
        process.terminate()
        try:
            return process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            return process.wait(timeout=5)
    return process.returncode


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser()
    temporary_root.mkdir(parents=True, exist_ok=True)
    temporary_root = temporary_root.resolve()
    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    evidence = Path(
        tempfile.mkdtemp(
            prefix=f"pdfquay-rotate-selected-pages-{run_stamp}-",
            dir=temporary_root,
        )
    )

    source = evidence / "source-with-existing-rotation.pdf"
    download = evidence / "downloaded-rotated.pdf"
    screenshot = evidence / "browser-after-download.png"
    server_log = evidence / "server.log"
    browser_diagnostics = evidence / "browser-diagnostics.json"
    verification_path = evidence / "page-verification.json"
    status_path = evidence / "run-status.json"
    browser_errors: list[str] = []
    verification: dict[str, Any] = {
        "passed": False,
        "expected_page_count": PAGE_COUNT,
        "actual_page_count": None,
        "page_count_passed": False,
        "selected_pages": list(ROTATED_PAGES),
        "page_range": ROTATION_RANGE,
        "added_rotation_degrees": ROTATION_ANGLE,
        "source_pages": [],
        "pages": [],
    }
    run_status: dict[str, Any] = {
        "result": "进行中",
        "return_code": None,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "evidence_files": [
            source.name,
            download.name,
            screenshot.name,
            server_log.name,
            browser_diagnostics.name,
            verification_path.name,
            "page-verification.txt",
            "exit-status.txt",
            status_path.name,
        ],
    }
    failure: BaseException | None = None
    server_return_code: int | None = None
    server_temp_files_after_shutdown: list[str] = []
    source_hash_before: str | None = None
    browser_summary: dict[str, Any] = {}

    print("开始 PDF 指定页面旋转浏览器冒烟检查。")
    try:
        create_pdf(source)
        source_hash_before = hashlib.sha256(source.read_bytes()).hexdigest()
        verification["source_pages"] = verify_source_fixture(source)
        write_page_verification(evidence, verification)

        environment = os.environ.copy()
        environment["PYTHONPATH"] = os.pathsep.join(
            filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
        )
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONUNBUFFERED"] = "1"

        process: subprocess.Popen[bytes] | None = None
        with tempfile.TemporaryDirectory(
            prefix="pdfquay-rotate-selected-pages-server-", dir=temporary_root
        ) as server_work:
            server_temporary = Path(server_work) / "server-temp"
            server_temporary.mkdir()
            environment["TMPDIR"] = str(server_temporary)
            with server_log.open("wb") as server_output:
                process = subprocess.Popen(
                    [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
                    cwd=ROOT,
                    env=environment,
                    stdout=server_output,
                    stderr=subprocess.STDOUT,
                )
                try:
                    url = read_server_url(process, server_log)
                    browser_summary = run_browser_flow(
                        url,
                        source,
                        download,
                        screenshot,
                        browser_errors,
                    )
                except BaseException as error:
                    failure = error
                finally:
                    server_return_code = stop_server(process)

            server_temp_files_after_shutdown = [
                path.name for path in server_temporary.iterdir()
            ]

        write_json(
            browser_diagnostics,
            {"browser_errors": browser_errors, "summary": browser_summary},
        )
        if failure is not None:
            raise failure
        if server_temp_files_after_shutdown:
            raise AssertionError(
                "本机服务关闭后仍有临时文件："
                + ", ".join(server_temp_files_after_shutdown)
            )
        assert download.is_file(), "浏览器未保存下载的 PDF"

        verify_output_pdf(source, download, evidence, verification)
        source_hash_after = hashlib.sha256(source.read_bytes()).hexdigest()
        run_status["source_sha256_before"] = source_hash_before
        run_status["source_sha256_after"] = source_hash_after
        run_status["source_unchanged"] = source_hash_before == source_hash_after
        assert source_hash_before == source_hash_after, "上传的源 PDF 内容发生变化"
        run_status["download_sha256"] = hashlib.sha256(download.read_bytes()).hexdigest()
        run_status["browser_summary"] = browser_summary
        run_status["server_return_code"] = server_return_code
        run_status["server_temp_files_after_shutdown"] = server_temp_files_after_shutdown
    except BaseException as error:
        failure = failure or error
        run_status["error_type"] = type(error).__name__
        run_status["error_message"] = str(error)
        if verification_path.exists():
            try:
                verification.update(json.loads(verification_path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                pass
    finally:
        if source_hash_before is not None and source.is_file():
            source_hash_after = hashlib.sha256(source.read_bytes()).hexdigest()
            run_status["source_sha256_before"] = source_hash_before
            run_status["source_sha256_after"] = source_hash_after
            run_status["source_unchanged"] = source_hash_before == source_hash_after
            if not run_status["source_unchanged"] and failure is None:
                failure = AssertionError("上传的源 PDF 内容发生变化")
        if failure is not None:
            run_status.setdefault("error_type", type(failure).__name__)
            run_status.setdefault("error_message", str(failure))
        write_json(
            browser_diagnostics,
            {"browser_errors": browser_errors, "summary": browser_summary},
        )
        run_status["result"] = "通过" if failure is None else "失败"
        run_status["return_code"] = 0 if failure is None else (
            130 if isinstance(failure, KeyboardInterrupt) else 1
        )
        run_status["server_return_code"] = server_return_code
        run_status["server_temp_files_after_shutdown"] = server_temp_files_after_shutdown
        run_status["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        run_status["evidence_directory"] = str(evidence)
        write_json(status_path, run_status)
        (evidence / "exit-status.txt").write_text(
            f"结果：{run_status['result']}\n返回码：{run_status['return_code']}\n",
            encoding="utf-8",
        )

    if failure is None:
        print(
            f"检查通过：共 {PAGE_COUNT} 页；页码范围 {ROTATION_RANGE}（"
            f"第 {', '.join(map(str, ROTATED_PAGES))} 页）"
            f"旋转 {ROTATION_ANGLE}°，源文件未改变。"
        )
    else:
        print(f"检查失败：{run_status.get('error_message', str(failure))}")
    print(f"证据目录：{evidence}")
    print(f"返回码：{run_status['return_code']}")
    return int(run_status["return_code"])


if __name__ == "__main__":
    raise SystemExit(main())
