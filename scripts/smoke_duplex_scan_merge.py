"""用真实浏览器验收双面扫描 PDF 交错合并与页序预览。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader

import smoke_duplex_scan_interleave as flow


ROOT = flow.ROOT
CLI = flow.CLI


def save_ui_download(
    page: Page,
    front_path: Path,
    back_path: Path,
    reverse_back: bool,
    evidence: Path,
    temporary: Path,
    name: str,
) -> dict[str, Any]:
    front_count = len(PdfReader(front_path).pages)
    back_count = len(PdfReader(back_path).pages)
    expected = flow.expected_mapping(
        front_count,
        back_count,
        reverse_back,
        front_file=front_path,
        back_file=back_path,
    )
    button = flow.download_button(page)
    visible = flow.wait_for_ui_mapping(page, button, expected)
    screenshot_path = evidence / f"{name}-preview.png"
    download_path = temporary / f"{name}-download.pdf"
    page.screenshot(path=screenshot_path, full_page=True)
    with page.expect_download(timeout=30000) as download_event:
        button.click()
    download_event.value.save_as(download_path)

    def source_markers(path: Path) -> tuple[int, ...]:
        markers: list[int] = []
        for pdf_page in PdfReader(path).pages:
            matches = flow.MARKER_PATTERN.findall(pdf_page.extract_text() or "")
            assert len(matches) == 1, (path, matches)
            markers.append(int(matches[0][1]))
        return tuple(markers)

    front_markers = source_markers(front_path)
    back_markers = source_markers(back_path)
    downloaded = flow.assert_downloaded_pdf(
        download_path,
        front_markers,
        back_markers,
        reverse_back,
        front_file=front_path,
        back_file=back_path,
    )
    assert downloaded["mapping"] == visible["mapping"], {
        "case": name,
        "preview": visible["mapping"],
        "download": downloaded["mapping"],
    }
    return {
        "screenshot": str(screenshot_path),
        "preview_mapping": visible["mapping"],
        **downloaded,
    }


def run_invalid_case(
    page: Page,
    front_path: Path,
    back_path: Path,
    evidence: Path,
    name: str,
    upload_order: tuple[str, str],
) -> dict[str, Any]:
    result = flow.run_ui_invalid_count(
        page,
        front_path,
        back_path,
        evidence / f"{name}-invalid-count.png",
        upload_order=upload_order,
    )
    assert result["error"] == flow.INVALID_COUNT_ERROR, result
    assert result["hint_visible"], result
    assert not result["download_enabled"], result
    assert result["download_event_count"] == 0, result
    assert result["download_request_count"] == 0, result
    return result


def write_evidence(
    evidence: Path,
    browser_lines: list[str],
    server_lines: list[str],
    summary: dict[str, Any],
) -> None:
    (evidence / "browser.log").write_text(
        "\n".join(browser_lines) + ("\n" if browser_lines else ""),
        encoding="utf-8",
    )
    (evidence / "server.log").write_text("".join(server_lines), encoding="utf-8")
    (evidence / "results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def main() -> Path:
    evidence = flow.evidence_directory()
    with tempfile.TemporaryDirectory(
        prefix="pdfquay-duplex-merge-inputs-", dir=os.environ.get("TMPDIR")
    ) as temporary:
        workspace = Path(temporary)
        front_two = workspace / "正面扫描-两页.pdf"
        back_forward = workspace / "反面扫描-正序两页.pdf"
        back_reverse = workspace / "反面扫描-倒序两页.pdf"
        front_three = workspace / "正面扫描-三页.pdf"
        front_one = workspace / "正面扫描-一页.pdf"
        back_one = workspace / "反面扫描-一页.pdf"
        back_three = workspace / "反面扫描-三页.pdf"
        sources = {
            "front_two": (front_two, "FRONT", (1, 2)),
            "back_forward": (back_forward, "BACK", (1, 2)),
            "back_reverse": (back_reverse, "BACK", (2, 1)),
            "front_three": (front_three, "FRONT", (1, 2, 3)),
            "front_one": (front_one, "FRONT", (1,)),
            "back_one": (back_one, "BACK", (1,)),
            "back_three": (back_three, "BACK", (1, 2, 3)),
        }
        for path, side, markers in sources.values():
            flow.create_pdf(path, side, markers)
        source_bytes_before = {
            path: path.read_bytes() for path, _, _ in sources.values()
        }
        return _run_smoke(
            evidence,
            workspace,
            {name: path for name, (path, _, _) in sources.items()},
            source_bytes_before,
        )


def _run_smoke(
    evidence: Path,
    temporary: Path,
    sources: dict[str, Path],
    source_bytes_before: dict[Path, bytes],
) -> Path:
    front_two = sources["front_two"]
    back_forward = sources["back_forward"]
    back_reverse = sources["back_reverse"]
    front_three = sources["front_three"]
    front_one = sources["front_one"]
    back_one = sources["back_one"]
    back_three = sources["back_three"]

    summary: dict[str, Any] = {
        "evidence_directory": str(evidence),
        "source_hashes_before": {
            path.name: hashlib.sha256(content).hexdigest()
            for path, content in source_bytes_before.items()
        },
        "cases": {},
        "browser_console_errors": [],
        "page_errors": [],
        "http_errors": [],
        "checks": {},
    }
    browser_lines: list[str] = []
    server_lines: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-duplex-merge-server-", dir=environment.get("TMPDIR")
    ) as server_temp_directory:
        server_temporary = Path(server_temp_directory) / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        server_reader: threading.Thread | None = None
        try:
            server_lines, ready, url_holder, server_reader = flow.start_server_log_reader(
                process
            )
            url = flow.read_server_url(process, server_lines, ready, url_holder)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    **flow.browser_launch_options(playwright)
                )
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()
                page.on(
                    "request",
                    lambda request: browser_lines.append(
                        f"REQUEST {request.method} {request.url}"
                    ),
                )

                def record_response(response) -> None:
                    browser_lines.append(f"RESPONSE {response.status} {response.url}")
                    if response.status >= 400:
                        error = {"status": response.status, "url": response.url}
                        http_errors.append(error)
                        if response.status >= 500:
                            browser_lines.append(f"HTTP_5XX {response.status} {response.url}")

                def record_console(message) -> None:
                    if message.type == "error":
                        entry = f"console.error: {message.text}"
                        console_errors.append(entry)
                        browser_lines.append(entry)

                def record_page_error(error) -> None:
                    entry = f"pageerror: {error}"
                    page_errors.append(entry)
                    browser_lines.append(entry)

                page.on("response", record_response)
                page.on("console", record_console)
                page.on("pageerror", record_page_error)
                try:
                    page.goto(url, wait_until="networkidle", timeout=30000)
                    flow.activate_duplex_panel(page)

                    front_inputs = flow.duplex_file_inputs(page)
                    front_index, back_index = flow.duplex_input_order(front_inputs)
                    front_inputs.nth(front_index).set_input_files(front_two)
                    front_inputs.nth(back_index).set_input_files(back_forward)
                    reverse_control = page.locator("#duplex-reverse-back")
                    assert not reverse_control.is_checked(), "倒序选项默认应为关闭"
                    button = flow.download_button(page)
                    summary["cases"]["two_pages_default_forward"] = save_ui_download(
                        page,
                        front_two,
                        back_forward,
                        False,
                        evidence,
                        temporary,
                        "2加2-默认正序",
                    )

                    front_inputs.nth(front_index).set_input_files(front_two)
                    front_inputs.nth(back_index).set_input_files(back_reverse)
                    reverse_control.set_checked(False)
                    flow.wait_for_ui_mapping(
                        page,
                        button,
                        flow.expected_mapping(2, 2, False, front_two, back_reverse),
                    )
                    summary["cases"]["reverse_file_unchecked"] = save_ui_download(
                        page,
                        front_two,
                        back_reverse,
                        False,
                        evidence,
                        temporary,
                        "2加2-倒序扫描文件-选项关闭",
                    )
                    reverse_control.set_checked(True)
                    flow.wait_for_ui_mapping(
                        page,
                        button,
                        flow.expected_mapping(2, 2, True, front_two, back_reverse),
                    )
                    summary["cases"]["reverse_file_checked"] = save_ui_download(
                        page,
                        front_two,
                        back_reverse,
                        True,
                        evidence,
                        temporary,
                        "2加2-倒序扫描文件-选项开启",
                    )

                    front_inputs.nth(front_index).set_input_files(front_three)
                    front_inputs.nth(back_index).set_input_files(back_forward)
                    reverse_control.set_checked(False)
                    summary["cases"]["three_plus_two"] = save_ui_download(
                        page,
                        front_three,
                        back_forward,
                        False,
                        evidence,
                        temporary,
                        "3加2-保留最后正面",
                    )
                    three_plus_two_pages = summary["cases"]["three_plus_two"]["pages"]
                    assert three_plus_two_pages[-1]["marker"] == "FRONT-3", (
                        three_plus_two_pages
                    )

                    for name, invalid_front, invalid_back in (
                        ("正面1页-反面3页", front_one, back_three),
                        ("正面3页-反面1页", front_three, back_one),
                    ):
                        result = run_invalid_case(
                            page,
                            invalid_front,
                            invalid_back,
                            evidence,
                            name,
                            upload_order=(
                                ("back", "front")
                                if invalid_front == front_one
                                else ("front", "back")
                            ),
                        )
                        summary["cases"][name] = result
                except BaseException as error:
                    summary["failure"] = {
                        "type": type(error).__name__,
                        "message": str(error),
                    }
                    try:
                        page.screenshot(
                            path=evidence / "failure-state.png", full_page=True
                        )
                    except Exception as screenshot_error:
                        summary["failure"]["screenshot_error"] = str(screenshot_error)
                    raise
                finally:
                    context.close()
                    browser.close()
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
            if server_reader is not None:
                server_reader.join(timeout=5)
            summary["browser_console_errors"] = console_errors
            summary["page_errors"] = page_errors
            summary["http_errors"] = http_errors
            summary["source_hashes_after"] = {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sources.values()
            }
            summary["checks"]["source_bytes_unchanged"] = all(
                path.read_bytes() == content
                for path, content in source_bytes_before.items()
            )
            summary["checks"]["no_page_errors"] = not page_errors
            summary["checks"]["no_http_5xx"] = not any(
                error["status"] >= 500 for error in http_errors
            )
            summary["checks"]["no_console_errors"] = not console_errors
            summary["checks"]["no_http_errors"] = not http_errors
            write_evidence(evidence, browser_lines, server_lines, summary)
        assert not any(server_temporary.iterdir()), "服务遗留了临时文件"

    assert summary["checks"]["source_bytes_unchanged"], summary
    assert summary["checks"]["no_page_errors"], summary
    assert summary["checks"]["no_http_5xx"], summary
    assert summary["checks"]["no_console_errors"], summary
    assert summary["checks"]["no_http_errors"], summary
    return evidence


def main_entry() -> None:
    evidence = main()
    summary = json.loads((evidence / "results.json").read_text(encoding="utf-8"))
    print(f"双面扫描合并真实浏览器验收通过：{evidence}")
    for name, case in summary["cases"].items():
        if "pages" in case:
            markers = "、".join(page["marker"] for page in case["pages"])
            print(f"{name}：{markers}")
        else:
            print(
                f"{name}：提示明确；下载按钮禁用；下载事件/请求均为 "
                f"{case['download_event_count']}/{case['download_request_count']}"
            )
    print("浏览器 console.error：")
    for error in summary["browser_console_errors"]:
        print(f"  {error}")
    print(f"日志、JSON 结果及截图：{evidence}")


if __name__ == "__main__":
    main_entry()
