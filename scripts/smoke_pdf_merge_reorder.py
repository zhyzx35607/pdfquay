"""通过真实浏览器验证 PDF 文件与页面重排。"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
import re
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterator

from playwright.sync_api import Page, Playwright, Response, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
SOURCES = (("A", "merge_A.pdf"), ("B", "merge_B.pdf"))
SOURCE_PAGE_COUNTS = {"A": 2, "B": 3}
EXPECTED_PAGES = [("B", 1), ("A", 1), ("B", 2), ("A", 2), ("B", 3)]
EXPECTED_DOWNLOAD_FILENAME = "已合并_合并文档.pdf"


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read the address printed by the local development server."""
    if process.stdout is None:
        raise AssertionError("服务进程没有可读取的输出")

    deadline = time.monotonic() + 20
    output = ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.25)
        if ready:
            output += os.read(process.stdout.fileno(), 4096).decode(errors="replace")
            match = re.search(r"http://127\.0\.0\.1:(\d+)", output)
            if match:
                return match.group(0)
        if process.poll() is not None:
            break
    raise AssertionError(
        "本机服务未能报告监听地址 "
        f"(退出状态：{process.poll()}): {output}"
    )


def page_markers(pdf_path: Path) -> list[tuple[str, int]]:
    """Extract the source and page marker from every downloaded page."""
    reader = PdfReader(pdf_path)
    markers: list[tuple[str, int]] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-MERGE-REORDER-([AB])-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append((matches[0][0], int(matches[0][1])))
    return markers


def stop_server(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if process.stdout is not None:
        process.stdout.close()


def expected_page_rows(page: Page) -> bool:
    return page.evaluate(
        """() => {
          const rows = [...document.querySelectorAll('#merge-pages .merge-page-row')];
          const expectedFiles = ['merge_B.pdf', 'merge_A.pdf', 'merge_B.pdf', 'merge_A.pdf', 'merge_B.pdf'];
          const expectedLabels = [
            '输出第 1 页 · 原第 1 页',
            '输出第 2 页 · 原第 1 页',
            '输出第 3 页 · 原第 2 页',
            '输出第 4 页 · 原第 2 页',
            '输出第 5 页 · 原第 3 页',
          ];
          return rows.length === expectedFiles.length && rows.every((row, index) =>
            row.querySelector('.merge-page-copy small')?.textContent === expectedFiles[index]
            && row.querySelector('.merge-page-copy strong')?.textContent === expectedLabels[index]
          );
        }"""
    )


def browser_launch_options(playwright: Playwright) -> dict[str, object]:
    """Resolve a preinstalled Chromium without attempting a browser install."""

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


@contextmanager
def short_playwright_tmpdir() -> Iterator[None]:
    """Keep Chromium's Unix-domain socket paths below the platform limit."""
    previous_tmpdir = os.environ.get("TMPDIR")
    original_tmpdir = previous_tmpdir or tempfile.gettempdir()
    directory_fd = os.open(original_tmpdir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        proc_tmpdir = f"/proc/{os.getpid()}/fd/{directory_fd}"
        with tempfile.TemporaryDirectory(prefix="pq-", dir=proc_tmpdir) as directory:
            try:
                os.environ["TMPDIR"] = directory
                yield
            finally:
                if previous_tmpdir is None:
                    os.environ.pop("TMPDIR", None)
                else:
                    os.environ["TMPDIR"] = previous_tmpdir
    finally:
        os.close(directory_fd)


def run_browser_flow(url: str, source_paths: dict[str, Path], download_path: Path) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    server_errors: list[str] = []
    preview_responses: list[Response] = []

    with short_playwright_tmpdir(), sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        try:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.set_default_timeout(15_000)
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
                if "/api/merge/preview" in response.url:
                    preview_responses.append(response)

            page.on("response", record_response)
            page.goto(url, wait_until="networkidle")
            page.locator(".tool-tab[data-tool='merge']").click()
            page.wait_for_function(
                """() => document.querySelector('#file-input')?.multiple === true"""
            )
            page.locator("#file-input").set_input_files(
                [str(source_paths[marker]) for marker, _filename in SOURCES]
            )

            page.wait_for_function(
                """() => document.querySelectorAll('#merge-files .merge-file-row').length === 2
                  && document.querySelector('#merge-summary')?.textContent.includes('输出 5 页')"""
            )
            file_rows = page.locator("#merge-files .merge-file-row")
            assert [
                row.locator(".merge-file-copy strong").inner_text() for row in file_rows.all()
            ] == ["merge_A.pdf", "merge_B.pdf"], "多选文件未按选取顺序显示"
            assert all(
                row.locator(".merge-file-copy small").inner_text().endswith(
                    f"· {SOURCE_PAGE_COUNTS[marker]} 页"
                )
                for (marker, _filename), row in zip(SOURCES, file_rows.all(), strict=True)
            ), "文件列表未显示各 PDF 的实际页数"
            assert "源页面 5 页，输出 5 页" in page.locator("#merge-summary").inner_text()
            assert not page.locator("#download-merged").is_disabled(), "合并下载按钮未启用"

            first_file = page.locator("#merge-files .merge-file-row").nth(0)
            first_file.locator("button[data-merge-action='down']").click()
            page.wait_for_function(
                """() => {
                  const rows = [...document.querySelectorAll('#merge-files .merge-file-row')];
                  return rows.length === 2
                    && rows[0].querySelector('.merge-file-copy strong')?.textContent === 'merge_B.pdf'
                    && rows[1].querySelector('.merge-file-copy strong')?.textContent === 'merge_A.pdf'
                    && document.querySelector('#merge-summary')?.textContent.includes('输出 5 页');
                }"""
            )

            page.locator("#merge-order-mode").select_option("pages")
            page.wait_for_function(
                """() => !document.querySelector('#merge-page-organizer')?.hidden
                  && document.querySelectorAll('#merge-pages .merge-page-row').length === 5"""
            )

            for page_index in (3, 2, 4):
                page.locator(
                    f"#merge-pages li[data-merge-page-index='{page_index}'] "
                    "button[data-merge-page-action='up']"
                ).click()
            page.wait_for_function(
                """() => {
                  const rows = [...document.querySelectorAll('#merge-pages .merge-page-row')];
                  const expectedFiles = ['merge_B.pdf', 'merge_A.pdf', 'merge_B.pdf', 'merge_A.pdf', 'merge_B.pdf'];
                  const expectedLabels = [
                    '输出第 1 页 · 原第 1 页',
                    '输出第 2 页 · 原第 1 页',
                    '输出第 3 页 · 原第 2 页',
                    '输出第 4 页 · 原第 2 页',
                    '输出第 5 页 · 原第 3 页',
                  ];
                  return rows.length === expectedFiles.length && rows.every((row, index) =>
                    row.querySelector('.merge-page-copy small')?.textContent === expectedFiles[index]
                    && row.querySelector('.merge-page-copy strong')?.textContent === expectedLabels[index]
                  );
                }"""
            )
            assert expected_page_rows(page), "页面 UI 顺序与预期不符"
            for width in (1280, 390):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.locator("#merge-pages .merge-page-copy").evaluate_all(
                    """copies => copies.length === 5 && copies.every(copy =>
                      [...copy.children].every(label =>
                        label.clientWidth > 0 && label.scrollWidth <= label.clientWidth
                      )
                    )"""
                ), f"{width}px 宽度下的文件名或原页码被裁切"
            page.set_viewport_size({"width": 1280, "height": 900})

            page.locator(
                "#merge-pages li[data-merge-page-index='4'] "
                "button[data-merge-page-action='select']"
            ).click()
            page.wait_for_function(
                """() => document.querySelector('#page-label')?.textContent.includes('输出第 5 页')
                  && (() => {
                    const image = document.querySelector('#page-wrap img.preview-image');
                    return image && image.complete && image.naturalWidth > 0 && image.naturalHeight > 0;
                  })()"""
            )
            assert preview_responses, "选择输出第 5 页后没有调用合并预览接口"
            preview = preview_responses[-1]
            assert preview.status == 200, (preview.status, preview.url)
            assert preview.headers.get("content-type", "").startswith("image/png")
            assert preview.headers.get("x-page") == "5", preview.headers
            assert preview.body().startswith(b"\x89PNG\r\n\x1a\n"), "预览响应不是 PNG"

            with page.expect_download(timeout=15_000) as download_info:
                page.locator("#download-merged").click()
            download = download_info.value
            assert download.suggested_filename == EXPECTED_DOWNLOAD_FILENAME, download.suggested_filename
            download.save_as(str(download_path))
            page.locator("#status").wait_for(state="attached")
            assert page.locator("#status").inner_text().startswith("已下载合并后的 PDF")
            context.close()
        finally:
            browser.close()

    assert not console_errors, f"浏览器 console.error: {console_errors}"
    assert not page_errors, f"浏览器 pageerror: {page_errors}"
    assert not server_errors, f"浏览器收到 HTTP 5xx: {server_errors}"


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-merge-reorder-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()

        source_paths = {marker: root / filename for marker, filename in SOURCES}
        source_hashes: dict[str, bytes] = {}
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "examples/merge_reorder/generate_sample.py"),
                str(root),
            ],
            cwd=ROOT,
            env=environment,
            check=True,
        )
        for marker, path in source_paths.items():
            source_hashes[marker] = hashlib.sha256(path.read_bytes()).digest()

        download_path = root / "merged.pdf"
        environment["TMPDIR"] = str(server_temporary)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            run_browser_flow(url, source_paths, download_path)
        finally:
            stop_server(process)

        assert page_markers(download_path) == EXPECTED_PAGES
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "examples/merge_reorder/verify_output.py"),
                str(root),
                str(download_path),
            ],
            cwd=ROOT,
            env=environment,
            check=True,
        )
        for marker, path in source_paths.items():
            assert hashlib.sha256(path.read_bytes()).digest() == source_hashes[marker]
        assert not any(server_temporary.iterdir()), "服务遗留了临时文件"

    print("PDFQuay 真实浏览器合并冒烟测试通过：A 为 2 页、B 为 3 页，输出 B-1、A-1、B-2、A-2、B-3。")


if __name__ == "__main__":
    main()
