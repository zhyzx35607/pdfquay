"""用干净虚拟环境和真实浏览器验证首次使用的 PDF 页码下载流程。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "acceptance/evidence/round5/first-use-recovery"
PAGE_MARKERS = ("PDFQUAY-FIRST-USE-ALPHA", "PDFQUAY-FIRST-USE-BRAVO", "PDFQUAY-FIRST-USE-CHARLIE")


def write_pdf(path: Path) -> None:
    import pymupdf

    with pymupdf.open() as document:
        for marker in PAGE_MARKERS:
            page = document.new_page(width=612, height=792)
            page.insert_text((72, 72), marker, fontsize=18)
        document.save(path)


def browser_executable() -> Path:
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    roots = []
    if configured and configured != "0":
        roots.append(Path(configured).expanduser())
    roots.append(Path.home() / ".cache" / "ms-playwright")
    candidates: list[Path] = []
    for root in roots:
        if root.is_file():
            candidates.append(root)
            continue
        if root.is_dir():
            candidates.extend(root.glob("chromium-*/chrome-linux64/chrome"))
            candidates.extend(root.glob("chromium-*/chrome-linux/chrome"))
            candidates.extend(root.glob("chromium-*/chrome-linux64/headless_shell"))
            candidates.extend(
                root.glob(
                    "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"
                )
            )
    executable_candidates = [path for path in candidates if path.is_file()]
    if not executable_candidates:
        raise AssertionError("找不到预装 Chromium；此脚本不会下载浏览器。")
    return sorted(executable_candidates, key=lambda path: path.stat().st_mtime)[-1]


def wait_for_server(process: subprocess.Popen[bytes], log: object) -> str:
    if process.stdout is None:
        raise AssertionError("正式服务没有可读取的启动输出。")
    deadline = time.monotonic() + 30
    collected = b""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.25)
        if ready:
            chunk = os.read(process.stdout.fileno(), 4096)
            log.write(chunk.decode(errors="replace"))
            log.flush()
            collected += chunk
            match = re.search(rb"http://127\.0\.0\.1:(\d+)", collected)
            if match:
                return match.group(0).decode()
        if process.poll() is not None:
            break
    raise AssertionError(
        f"正式服务未报告监听地址（退出码 {process.poll()}）："
        f"{collected.decode(errors='replace')}"
    )


def run_browser_flow(url: str, source: Path, downloaded: Path, chromium: Path) -> dict[str, object]:
    from playwright.sync_api import Response, sync_playwright

    console_errors: list[str] = []
    page_errors: list[str] = []
    server_errors: list[str] = []
    snapshots: dict[str, str] = {}
    browser_log: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=str(chromium),
        )
        try:
            context = browser.new_context(accept_downloads=True, viewport={"width": 1365, "height": 1000})
            page = context.new_page()
            page.set_default_timeout(20_000)
            page.on(
                "console",
                lambda message: console_errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            def record_response(response: Response) -> None:
                if response.status >= 500:
                    server_errors.append(f"{response.status} {response.url}")

            page.on("response", record_response)
            response = page.goto(url, wait_until="networkidle")
            assert response is not None and response.status == 200, "首页未成功打开。"
            assert page.title() == "给 PDF 加上页码 · pdfquay", page.title()
            assert page.locator(".tool-tab[data-tool='numbers']").get_attribute("aria-pressed") == "true"
            assert page.locator("#intro-title").inner_text() == "给 PDF 加上页码"
            assert page.locator("#download").is_disabled(), "未上传文件时下载按钮应禁用。"
            EVIDENCE.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(EVIDENCE / "01-default-page.png"), full_page=True)
            snapshots["default_tool"] = page.locator("#intro-title").inner_text()
            browser_log.append("首页：HTTP 200；默认工具、页面标题和下载按钮状态正确。")

            page.locator("#file-input").set_input_files(str(source))
            page.wait_for_function(
                """() => {
                  const image = document.querySelector('#page-wrap img.preview-image');
                  return document.querySelector('#download')?.disabled === false
                    && image?.complete && image.naturalWidth > 0 && image.naturalHeight > 0
                    && document.querySelector('#page-count')?.textContent.includes('3 页');
                }""",
                timeout=30_000,
            )
            page.screenshot(path=str(EVIDENCE / "02-uploaded-preview.png"), full_page=True)
            snapshots["uploaded_preview"] = "已上传 3 页，页码预览已显示，下载按钮已启用。"
            browser_log.append("上传：选择 source.pdf 后，三页信息和预览已加载。")

            with page.expect_download(timeout=30_000) as download_event:
                page.locator("#download").click()
            download = download_event.value
            download.save_as(str(downloaded))
            page.wait_for_function(
                "document.querySelector('#status')?.textContent.includes('已下载带页码的 PDF')",
                timeout=10_000,
            )
            page.screenshot(path=str(EVIDENCE / "03-download-complete.png"), full_page=True)
            snapshots["download"] = download.suggested_filename
            browser_log.append(f"下载：浏览器保存 {download.suggested_filename}，页面显示成功状态。")
            context.close()
        finally:
            browser.close()

    assert not console_errors, f"浏览器 console.error：{console_errors}"
    assert not page_errors, f"浏览器 pageerror：{page_errors}"
    assert not server_errors, f"浏览器收到 HTTP 5xx：{server_errors}"
    browser_log.extend(("console.error：0", "pageerror：0", "HTTP 5xx：0"))
    (EVIDENCE / "browser.log").write_text("\n".join(browser_log) + "\n", encoding="utf-8")
    return snapshots


def verify_download(source: Path, downloaded: Path) -> dict[str, object]:
    from pypdf import PdfReader

    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    source_reader = PdfReader(source)
    result_reader = PdfReader(downloaded)
    source_text = [(page.extract_text() or "").strip() for page in source_reader.pages]
    result_text = [(page.extract_text() or "").strip() for page in result_reader.pages]
    assert len(source_text) == len(PAGE_MARKERS), len(source_text)
    assert len(result_text) == len(PAGE_MARKERS), len(result_text)
    for index, marker in enumerate(PAGE_MARKERS):
        assert marker in source_text[index], (index + 1, source_text[index])
        assert marker in result_text[index], (index + 1, result_text[index])
        assert re.search(rf"(?<!\w){index + 1}(?!\w)", result_text[index]), result_text[index]
        assert len(result_text[index]) > len(source_text[index]), (
            index + 1,
            source_text[index],
            result_text[index],
        )
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    return {
        "source_sha256": source_hash,
        "source_page_count": len(source_reader.pages),
        "download_page_count": len(result_reader.pages),
        "page_markers_in_order": [
            next(marker for marker in PAGE_MARKERS if marker in text)
            for text in result_text
        ],
        "added_page_numbers": [1, 2, 3],
        "source_unchanged": True,
        "downloaded_bytes": downloaded.stat().st_size,
    }


def stop_server(process: subprocess.Popen[bytes]) -> int:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    return int(process.returncode or 0)


def run_clean_environment(tmp_root: Path) -> dict[str, object]:
    environment_root = tmp_root / "environment"
    server_tmp = tmp_root / "server-tmp"
    server_tmp.mkdir(parents=True)
    venv = environment_root / "venv"
    pip_log_path = EVIDENCE / "install.log"
    environment_root.mkdir(parents=True)
    subprocess.run(
        [sys.executable, "-m", "venv", str(venv)],
        cwd=ROOT,
        check=True,
        env={**os.environ, "TMPDIR": str(environment_root), "PYTHONDONTWRITEBYTECODE": "1"},
        stdout=subprocess.DEVNULL,
    )
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    install_command = [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "--no-cache-dir",
        str(ROOT),
    ]
    install_environment = {
        **os.environ,
        "TMPDIR": str(environment_root),
        "PIP_NO_CACHE_DIR": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    with pip_log_path.open("w", encoding="utf-8") as log:
        log.write("命令：" + subprocess.list2cmdline(install_command) + "\n")
        log.flush()
        result = subprocess.run(
            install_command,
            cwd=ROOT,
            env=install_environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
        )
    if result.returncode:
        raise AssertionError(f"干净环境安装失败；详情见 {pip_log_path}。")

    source = tmp_root / "source.pdf"
    downloaded = tmp_root / "downloaded-numbered.pdf"
    write_pdf(source)
    shutil.copy2(source, EVIDENCE / "source.pdf")
    server_command = [str(python), "-m", "pdfquay", "serve", "--host", "127.0.0.1", "--port", "0"]
    server_environment = {
        **install_environment,
        "TMPDIR": str(server_tmp),
        "PLAYWRIGHT_BROWSERS_PATH": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
    }
    with (EVIDENCE / "service.log").open("w", encoding="utf-8") as service_log:
        service_log.write("命令：" + subprocess.list2cmdline(server_command) + "\n")
        service_log.flush()
        process = subprocess.Popen(
            server_command,
            cwd=ROOT,
            env=server_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = wait_for_server(process, service_log)
            browser_result = run_browser_flow(url, source, downloaded, browser_executable())
        finally:
            service_exit = stop_server(process)
        if process.stdout is not None:
            remaining = process.stdout.read().decode(errors="replace")
            service_log.write(remaining)
            process.stdout.close()
    assert service_exit in (0, -signal.SIGTERM), (
        f"正式服务异常退出，退出码为 {service_exit}。"
    )
    pdf_result = verify_download(source, downloaded)
    shutil.copy2(downloaded, EVIDENCE / "downloaded-numbered.pdf")
    assert not any(server_tmp.iterdir()), "正式服务遗留临时文件。"
    return {
        "install_command": subprocess.list2cmdline(install_command),
        "serve_command": subprocess.list2cmdline(server_command),
        "server_exit_code": service_exit,
        "browser": browser_result,
        "pdf": pdf_result,
        "browser_executable": browser_executable().name,
    }


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    configured_tmp = os.environ.get("TMPDIR")
    if not configured_tmp:
        raise SystemExit("请将 TMPDIR 指向工作区内的临时目录后运行此脚本。")
    tmp_path = Path(configured_tmp).resolve()
    if not tmp_path.is_dir() or not tmp_path.is_relative_to(ROOT):
        raise SystemExit("TMPDIR 必须是仓库工作区内已存在的目录。")
    result: dict[str, object] = {"script_exit_code": 1}
    try:
        with tempfile.TemporaryDirectory(prefix="pdfquay-first-use-", dir=tmp_path) as temporary:
            details = run_clean_environment(Path(temporary))
            result.update(details)
        result["script_exit_code"] = 0
        result["result"] = "通过"
        print("首次使用真实浏览器验证通过：正式 CLI 启动、默认页码处理与下载均成功。")
        print("pypdf 核验：3 页顺序正确，页码 1、2、3 已添加，源文件哈希未变。")
        print("浏览器诊断：console.error=0、pageerror=0、HTTP 5xx=0。")
        print("证据目录：acceptance/evidence/round5/first-use-recovery")
        return 0
    finally:
        (EVIDENCE / "verification.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (EVIDENCE / "exit-code.txt").write_text(
            f"{result['script_exit_code']}\n", encoding="utf-8"
        )


if __name__ == "__main__":
    raise SystemExit(main())
