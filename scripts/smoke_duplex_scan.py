#!/usr/bin/env python3
"""Exercise the duplex CLI and local browser flow with synthetic PDFs."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

try:
    import pymupdf
except ImportError as error:
    raise SystemExit("依赖缺失：请先安装项目依赖 PyMuPDF。") from error


ROOT = Path(__file__).resolve().parents[1]
MARKER_PATTERN = re.compile(r"PDFQUAY_DUPLEX_PAGE_(\d{2})")


def write_pdf(path: Path, markers: list[int]) -> None:
    document = pymupdf.open()
    try:
        for marker in markers:
            page = document.new_page()
            page.insert_text(
                (72, 72), f"PDFQUAY_DUPLEX_PAGE_{marker:02d}", fontsize=24
            )
            page.insert_text((72, 104), f"Searchable marker {marker:02d}", fontsize=12)
        document.save(path, garbage=4, deflate=True)
    finally:
        document.close()


def pdf_markers(path: Path) -> list[int]:
    with pymupdf.open(path) as document:
        return [
            int(marker)
            for page in document
            for marker in MARKER_PATTERN.findall(page.get_text("text"))
        ]


def verify_pdf(path: Path, expected: list[int], label: str) -> None:
    with pymupdf.open(path) as document:
        if document.page_count != len(expected):
            raise AssertionError(
                f"{label}页数不符：预期 {len(expected)}，实际 {document.page_count}。"
            )
    actual = pdf_markers(path)
    if actual != expected:
        raise AssertionError(f"{label}标记顺序不符：预期 {expected}，实际 {actual}。")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pdfquay_executable() -> str:
    executable = shutil.which("pdfquay")
    if executable is None:
        raise RuntimeError("找不到已安装的 pdfquay 命令，请先安装项目。")
    return executable


def run_cli(fronts: Path, backs: Path, output: Path) -> None:
    executable = pdfquay_executable()
    command = [
        executable,
        "duplex",
        str(fronts),
        str(backs),
        "--reverse-back",
        "-o",
        str(output),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            "双面 CLI 命令失败：\n"
            f"$ {' '.join(command)}\n{result.stdout}{result.stderr}"
        )
    verify_pdf(output, [1, 2, 3, 4, 5, 6], "CLI 输出")
    print(f"实际 CLI 命令通过：{' '.join(command)}")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def wait_for_server(process: subprocess.Popen[bytes], url: str) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"pdfquay serve 提前退出，状态码 {process.returncode}。")
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(0.2)
    raise TimeoutError("等待本机 pdfquay serve 启动超时。")


def start_server() -> tuple[subprocess.Popen[bytes], str]:
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    process = subprocess.Popen(
        [
            pdfquay_executable(),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        wait_for_server(process, url)
    except Exception as error:
        stop_server(process)
        stderr = process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
        if stderr:
            raise RuntimeError(f"{error}\n服务启动错误输出：\n{stderr}") from error
        raise
    return process, url


def stop_server(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def assert_counts(page, fronts: int, backs: int) -> str:
    counts = page.locator("#duplex-counts")
    counts.filter(has_text=f"正面 {fronts} 页").filter(
        has_text=f"背面 {backs} 页"
    ).filter(has_text=f"输出 {fronts + backs} 页").wait_for()
    return counts.inner_text().strip()


def assert_preview_pairs(
    page, expected: list[tuple[int, int | None]], label: str
) -> list[tuple[int, int | None]]:
    page.wait_for_function(
        """(count) => document.querySelectorAll(
          '#duplex-preview .duplex-pair'
        ).length === count""",
        arg=len(expected),
    )
    rows = page.locator("#duplex-preview .duplex-pair").evaluate_all(
        """(nodes) => nodes.map((node) => [
          node.querySelector('.front-page')?.textContent || '',
          node.querySelector('.back-page')?.textContent || null,
        ])"""
    )
    actual: list[tuple[int, int | None]] = []
    for front_text, back_text in rows:
        front_match = re.search(r"第\s*(\d+)\s*页", front_text)
        back_match = re.search(r"第\s*(\d+)\s*页", back_text or "")
        if not front_match or (back_text is not None and not back_match):
            raise AssertionError(f"{label}预览页码无法识别：{rows!r}。")
        actual.append(
            (int(front_match.group(1)), int(back_match.group(1)) if back_match else None)
        )
    if actual != expected:
        raise AssertionError(f"{label}配对预览不符：预期 {expected}，实际 {actual}。")
    return actual


def verify_preview_matches_download(
    pairs: list[tuple[int, int | None]],
    fronts: list[int],
    backs: list[int],
    pdf_path: Path,
    label: str,
) -> None:
    preview_order = []
    for front_page, back_page in pairs:
        preview_order.append(fronts[front_page - 1])
        if back_page is not None:
            preview_order.append(backs[back_page - 1])
    downloaded_order = pdf_markers(pdf_path)
    if preview_order != downloaded_order:
        raise AssertionError(
            f"{label}配对预览与下载 PDF 顺序不一致："
            f"预览 {preview_order}，下载 {downloaded_order}。"
        )


def run_ui_test(
    url: str,
    workdir: Path,
    screenshots: Path,
    legal_fronts: Path,
    legal_backs: Path,
    mismatch_fronts: Path,
    mismatch_backs: Path,
) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "依赖缺失：浏览器冒烟需要已安装的 playwright Python 包。"
        ) from error

    browser_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    executable_path = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if browser_path:
        print(f"使用 PLAYWRIGHT_BROWSERS_PATH={browser_path}")
    if executable_path:
        print(f"使用指定 Chromium：{executable_path}")

    with sync_playwright() as playwright:
        try:
            launch_options = {"headless": True}
            if executable_path:
                launch_options["executable_path"] = executable_path
            browser = playwright.chromium.launch(**launch_options)
        except Exception as error:
            hint = (
                f"PLAYWRIGHT_BROWSERS_PATH={browser_path} 下"
                if browser_path
                else "Playwright 默认浏览器目录下"
            )
            raise RuntimeError(
                f"无法启动现有 Chromium（{hint}）；脚本不会安装浏览器。{error}"
            ) from error

        try:
            page = browser.new_page(viewport={"width": 1280, "height": 1000})
            page.set_default_timeout(10000)
            browser_errors: list[str] = []
            page.on(
                "console",
                lambda message: browser_errors.append(
                    f"console.{message.type}: {message.text}"
                )
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: browser_errors.append(str(error)))
            page.on(
                "response",
                lambda response: browser_errors.append(
                    f"HTTP {response.status}: {response.url}"
                )
                if response.status >= 400
                else None,
            )
            page.goto(url, wait_until="networkidle")
            page.get_by_role("button", name="双面扫描整理").click()
            fronts_input = page.locator("#duplex-fronts")
            backs_input = page.locator("#duplex-backs")
            reverse_back = page.locator("#duplex-reverse-back")
            download_button = page.locator("#duplex-download")

            fronts_input.set_input_files(str(legal_fronts))
            backs_input.set_input_files(str(legal_backs))
            counts = assert_counts(page, fronts=4, backs=3)
            if reverse_back.is_checked():
                raise AssertionError("反序背面选项不是默认关闭。")
            if not download_button.is_enabled():
                raise AssertionError("正面多一页的合法组合未启用下载。")

            default_pairs = assert_preview_pairs(
                page, [(1, 1), (2, 2), (3, 3), (4, None)], "默认顺序"
            )
            default_path = workdir / "ui-default.pdf"
            with page.expect_download(timeout=15000) as download_event:
                download_button.click()
            default_download = download_event.value
            default_download.save_as(str(default_path))
            default_order = [1, 6, 3, 4, 5, 2, 7]
            verify_pdf(default_path, default_order, "默认顺序网页下载")
            verify_preview_matches_download(
                default_pairs,
                [1, 3, 5, 7],
                [6, 4, 2],
                default_path,
                "默认顺序网页",
            )
            page.screenshot(
                path=str(screenshots / "duplex-default.png"),
                full_page=True,
                animations="disabled",
            )

            reverse_back.check()
            if not reverse_back.is_checked():
                raise AssertionError("无法切换到背面倒序。")
            reversed_pairs = assert_preview_pairs(
                page, [(1, 3), (2, 2), (3, 1), (4, None)], "背面倒序"
            )
            reversed_path = workdir / "ui-reversed.pdf"
            with page.expect_download(timeout=15000) as download_event:
                download_button.click()
            reversed_download = download_event.value
            reversed_download.save_as(str(reversed_path))
            reversed_order = [1, 2, 3, 4, 5, 6, 7]
            verify_pdf(reversed_path, reversed_order, "背面倒序网页下载")
            verify_preview_matches_download(
                reversed_pairs,
                [1, 3, 5, 7],
                [6, 4, 2],
                reversed_path,
                "背面倒序网页",
            )
            page.screenshot(
                path=str(screenshots / "duplex-reversed.png"),
                full_page=True,
                animations="disabled",
            )

            fronts_input.set_input_files(str(mismatch_fronts))
            backs_input.set_input_files(str(mismatch_backs))
            status_label = page.locator("#duplex-status")
            status_label.filter(has_text="背面 PDF 有 4 页").wait_for()
            status = status_label.inner_text().strip()
            counts_text = page.locator("#duplex-counts").inner_text().strip()
            if not all(
                phrase in counts_text
                for phrase in ("正面 2 页", "背面 4 页", "页数不匹配")
            ):
                raise AssertionError(f"错配时未同时显示两份 PDF 页数：{counts_text!r}。")
            if not all(
                phrase in status
                for phrase in (
                    "正面 PDF 有 2 页",
                    "背面 PDF 有 4 页",
                    "仅支持两者页数相同",
                    "请检查扫描结果后重试",
                )
            ):
                raise AssertionError(
                    f"页数错配未显示可操作的中文提示：{status!r}。"
                )
            if download_button.is_enabled():
                raise AssertionError("背面多于正面时仍允许下载。")
            page.screenshot(
                path=str(screenshots / "duplex-mismatch.png"),
                full_page=True,
                animations="disabled",
            )
            if browser_errors:
                raise AssertionError(
                    "浏览器出现错误或 HTTP 5xx：\n" + "\n".join(browser_errors)
                )
            print(f"网页计数通过：{counts}")
            print("浏览器检查通过：无 console.error、pageerror 或 HTTP 5xx。")
        finally:
            browser.close()


def main() -> int:
    temp_root = Path(tempfile.gettempdir())
    if os.environ.get("TMPDIR"):
        temp_root = Path(os.environ["TMPDIR"]).expanduser()
    screenshots = temp_root / "pdfquay-duplex-smoke"
    screenshots.mkdir(parents=True, exist_ok=True)

    try:
        with tempfile.TemporaryDirectory(
            prefix="pdfquay-duplex-smoke-", dir=temp_root
        ) as temporary_directory:
            workdir = Path(temporary_directory)
            cli_fronts = workdir / "cli-fronts.pdf"
            cli_backs = workdir / "cli-backs.pdf"
            cli_output = workdir / "cli-restored.pdf"
            legal_fronts = workdir / "fronts-four-pages.pdf"
            legal_backs = workdir / "backs-three-pages.pdf"
            mismatch_fronts = workdir / "mismatch-fronts.pdf"
            mismatch_backs = workdir / "mismatch-backs.pdf"

            write_pdf(cli_fronts, [1, 3, 5])
            write_pdf(cli_backs, [6, 4, 2])
            write_pdf(legal_fronts, [1, 3, 5, 7])
            write_pdf(legal_backs, [6, 4, 2])
            write_pdf(mismatch_fronts, [1, 3])
            write_pdf(mismatch_backs, [6, 4, 2, 8])
            input_hashes = {
                path: sha256(path)
                for path in (
                    cli_fronts,
                    cli_backs,
                    legal_fronts,
                    legal_backs,
                    mismatch_fronts,
                    mismatch_backs,
                )
            }

            run_cli(cli_fronts, cli_backs, cli_output)
            if sha256(cli_fronts) != input_hashes[cli_fronts] or sha256(
                cli_backs
            ) != input_hashes[cli_backs]:
                raise AssertionError("CLI 修改了输入 PDF。")
            print("CLI 通过：倒序背面输出严格为 1..6，输入 SHA-256 未变。")

            server, url = start_server()
            try:
                run_ui_test(
                    url,
                    workdir,
                    screenshots,
                    legal_fronts,
                    legal_backs,
                    mismatch_fronts,
                    mismatch_backs,
                )
            finally:
                stop_server(server)

            changed_inputs = [
                path for path, original_hash in input_hashes.items()
                if sha256(path) != original_hash
            ]
            if changed_inputs:
                raise AssertionError(f"网页流程修改了输入 PDF：{changed_inputs}。")
            print("网页通过：默认/倒序预览与下载一致，错配提示可操作。")
            print(f"复核截图：{screenshots}")
    except Exception as error:
        print(f"双面扫描冒烟失败：{error}", file=sys.stderr)
        print(f"截图目录（若已生成）：{screenshots}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
