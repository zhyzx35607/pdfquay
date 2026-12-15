from pathlib import Path
import os
import sys

from playwright.sync_api import sync_playwright
from pypdf import PdfReader
import pymupdf

url = sys.argv[1]
source_path = Path(sys.argv[2])
download_path = Path(sys.argv[3])
artifact_dir = Path(sys.argv[4])
browser_errors = []

with sync_playwright() as playwright:
    browser_options = {"headless": True}
    expected_executable = Path(playwright.chromium.executable_path)
    if not expected_executable.is_file():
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
        assert cached_executables, f"未找到预装 Chromium：{browser_cache}"
        browser_options["executable_path"] = str(cached_executables[-1])
    browser = playwright.chromium.launch(**browser_options)
    context = browser.new_context(accept_downloads=True)
    page = context.new_page()
    page.on("console", lambda message: browser_errors.append(f"console: {message.text}") if message.type == "error" else None)
    page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: browser_errors.append(f"HTTP {response.status}: {response.url}") if response.status >= 500 else None)

    page.goto(url, wait_until="networkidle", timeout=30000)
    page.locator("#file-input").set_input_files(source_path)
    page.wait_for_function(
        "document.querySelector('#page-count').textContent === '2 页'",
        timeout=30000,
    )
    page.wait_for_selector(".preview-image", timeout=30000)
    page.screenshot(path=artifact_dir / "page-before-download.png", full_page=True)

    download_button = page.locator("#download")
    assert download_button.is_enabled(), "下载按钮仍处于禁用状态"
    with page.expect_download(timeout=30000) as download_event:
        download_button.click()
    download = download_event.value
    download.save_as(download_path)
    page.wait_for_function(
        "document.querySelector('#status').textContent.includes('已下载')",
        timeout=30000,
    )
    page.screenshot(path=artifact_dir / "page-after-download.png", full_page=True)

    reader = PdfReader(str(download_path))
    assert len(reader.pages) == 2, f"下载 PDF 页数错误：{len(reader.pages)}"
    extracted = [pdf_page.extract_text() or "" for pdf_page in reader.pages]
    for index, text in enumerate(extracted, start=1):
        sample = f"PDFQUAY-SMOKE-PAGE-{index}"
        assert sample in text, f"第 {index} 页缺少样例文字：{sample}"

    with pymupdf.open(download_path) as document:
        for index, page_document in enumerate(document, start=1):
            footer_numbers = [
                word[4]
                for word in page_document.get_text("words")
                if word[1] > page_document.rect.height - 45
            ]
            assert str(index) in footer_numbers, (
                f"第 {index} 页未找到页脚页码：{footer_numbers}"
            )

    assert not browser_errors, "浏览器错误或 HTTP 5xx：\n" + "\n".join(browser_errors)
    print(f"网页上传、处理、下载成功：{download_path}")
    print("pypdf 回读：2 页，样例文字与页脚页码均符合预期。")
    print("浏览器 console.error、pageerror、HTTP 5xx：0")
    context.close()
    browser.close()
