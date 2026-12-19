"""Exercise fixed-count PDF batch splitting through a real browser session."""

from __future__ import annotations

import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf
from playwright.sync_api import Locator, Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 7
PAGES_PER_FILE = 3
SOURCE_ROTATIONS = [0, 90, 180, 270, 0, 90, 180]

BATCH_TAB_SELECTORS = (
    "[data-tool='batch-split']",
    "[data-tool='batch']",
    "[data-tool='batch_split']",
    "[data-tool='batchsplit']",
)
BATCH_MODE_SELECTORS = (
    "input[name='split-mode'][value='batch']",
    "input[name='split-mode'][value='fixed']",
    "input[name='split-mode'][value='fixed-count']",
    "input[name='split-mode'][value='batch-split']",
    "input[name='split_mode'][value='batch']",
    "input[name='split_mode'][value='fixed']",
    "input[name='split_mode'][value='fixed-count']",
    "input[name='split_mode'][value='batch-split']",
    "#split-mode-batch",
    "#batch-split-mode",
    "[data-split-mode='batch']",
    "[data-split-mode='fixed']",
    "[data-split-mode='fixed-count']",
    "[data-split-mode='batch-split']",
)
BATCH_SIZE_SELECTORS = (
    "#batch-size",
    "#pages-per-file",
    "#batch-pages",
    "#batch-pages-per-file",
    "input[name='pages_per_file']",
    "input[name='batch-size']",
    "input[data-role='pages-per-file']",
    "input[data-batch-pages-per-file]",
)
BATCH_RANGE_SELECTORS = (
    "#batch-ranges",
    "#batch-split-ranges",
    "#batch-range-list",
    "[data-batch-ranges]",
    ".batch-ranges",
    ".batch-range-list",
)
BATCH_DOWNLOAD_SELECTORS = (
    "#download-batch-split",
    "#download-batch",
    "#download-batch-split-zip",
    "#download-split-batch",
    "#download-split",
)
BATCH_PANEL_SELECTORS = (
    "[data-tool-panel='batch-split']",
    "[data-tool-panel='batch']",
    "[data-tool-panel='batch_split']",
    "[data-batch-panel]",
    ".batch-split-settings",
    ".batch-settings",
)
BATCH_ERROR_SELECTORS = (
    "#batch-size-error",
    "#pages-per-file-error",
    "#batch-pages-error",
    "#batch-pages-per-file-error",
    "[data-batch-size-error]",
    "[data-role='batch-size-error']",
    ".batch-size-error",
    ".pages-per-file-error",
    ".batch-pages-error",
    "[class*='batch'][class*='error']",
    "[class*='pages'][class*='error']",
)


@dataclass(frozen=True)
class PdfDetails:
    markers: list[int]
    rotations: list[int]
    media_boxes: list[tuple[float, ...]]
    crop_boxes: list[tuple[float, ...]]


@dataclass
class Service:
    process: subprocess.Popen[bytes]
    lines: list[str]
    ready: threading.Event
    url: list[str]
    reader: threading.Thread

    def wait_url(self, timeout: float = 20) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready.wait(0.1):
                return self.url[0]
            if self.process.poll() is not None:
                break
        output = "".join(self.lines)
        raise AssertionError(
            "The local service did not report its URL "
            f"(exit code: {self.process.poll()}): {output}"
        )

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.reader.join(timeout=3)
        if self.process.stdout is not None:
            self.process.stdout.close()


def create_pdf(path: Path, page_count: int = PAGE_COUNT) -> None:
    """Create marker pages with varied media boxes, crop boxes, and rotations."""
    widths = [420, 488, 560, 512, 462, 548, 608]
    heights = [600, 704, 644, 756, 668, 720, 792]
    crop_margins = {
        2: (12, 18, 20, 24),
        4: (20, 16, 28, 30),
        6: (14, 22, 24, 18),
    }
    with pymupdf.open() as document:
        for page_number in range(1, page_count + 1):
            page = document.new_page(
                width=widths[page_number - 1],
                height=heights[page_number - 1],
            )
            page.insert_text(
                (36, 54),
                f"PDFQUAY-BATCH-PAGE-{page_number}",
                fontsize=18,
            )
            if page_number in crop_margins:
                left, top, right, bottom = crop_margins[page_number]
                page.set_cropbox(
                    pymupdf.Rect(
                        left,
                        top,
                        page.mediabox.width - right,
                        page.mediabox.height - bottom,
                    )
                )
            page.set_rotation(SOURCE_ROTATIONS[page_number - 1])
        document.save(path)


def _rounded_box(box: Any) -> tuple[float, ...]:
    return tuple(round(float(value), 4) for value in box)


def inspect_pdf(pdf_bytes: bytes) -> PdfDetails:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    markers: list[int] = []
    rotations: list[int] = []
    media_boxes: list[tuple[float, ...]] = []
    crop_boxes: list[tuple[float, ...]] = []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        assert len(reader.pages) == document.page_count
        for page, reader_page in zip(document, reader.pages, strict=True):
            text = reader_page.extract_text() or ""
            matches = re.findall(r"PDFQUAY-BATCH-PAGE-(\d+)\b", text)
            assert len(matches) == 1, (text, matches)
            markers.append(int(matches[0]))
            rotation = int(reader_page.rotation or 0)
            assert rotation == page.rotation, (rotation, page.rotation)
            rotations.append(rotation)
            media_boxes.append(_rounded_box(page.mediabox))
            crop_boxes.append(_rounded_box(page.cropbox))
    return PdfDetails(markers, rotations, media_boxes, crop_boxes)


def assert_pdf_group(
    pdf_bytes: bytes,
    expected_pages: list[int],
    source_details: PdfDetails,
) -> None:
    details = inspect_pdf(pdf_bytes)
    indexes = [page - 1 for page in expected_pages]
    assert details.markers == expected_pages, details.markers
    assert details.rotations == [source_details.rotations[index] for index in indexes]
    assert details.media_boxes == [source_details.media_boxes[index] for index in indexes]
    assert details.crop_boxes == [source_details.crop_boxes[index] for index in indexes]


def start_service(environment: dict[str, str]) -> Service:
    process = subprocess.Popen(
        [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if process.stdout is None:
        raise AssertionError("The service has no captured output")

    lines: list[str] = []
    ready = threading.Event()
    url: list[str] = []
    url_pattern = re.compile(r"http://127\.0\.0\.1:(\d+)")

    def read_output() -> None:
        assert process.stdout is not None
        for raw_line in iter(process.stdout.readline, b""):
            line = raw_line.decode(errors="replace")
            lines.append(line)
            match = url_pattern.search(line)
            if match and not url:
                url.append(match.group(0))
                ready.set()

    reader = threading.Thread(target=read_output, name="pdfquay-service-log", daemon=True)
    reader.start()
    return Service(process, lines, ready, url, reader)


def browser_launch_options(playwright: Any) -> dict[str, object]:
    """Resolve a preinstalled Chromium without attempting a browser install."""

    def executables(root: Path) -> list[Path]:
        if root.is_file():
            return [root]
        if not root.is_dir():
            return []
        found = [
            *root.glob("chromium-*/chrome-linux64/chrome"),
            *root.glob("chromium-*/chrome-linux/chrome"),
            *root.glob("chromium-*/chrome-linux64/headless_shell"),
        ]
        return [path for path in found if path.is_file()]

    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured and configured != "0":
        candidates = executables(Path(configured).expanduser())
        if not candidates:
            raise AssertionError(
                f"No preinstalled Chromium was found in PLAYWRIGHT_BROWSERS_PATH={configured}"
            )
        return {"headless": True, "executable_path": str(candidates[-1])}

    candidates: list[Path] = []
    package_executable = Path(playwright.chromium.executable_path)
    if package_executable.is_file():
        candidates.append(package_executable)
    if not configured or configured == "0":
        candidates.extend(executables(Path.home() / ".cache" / "ms-playwright"))
    unique = list(dict.fromkeys(candidates))
    if not unique:
        location = configured or str(Path.home() / ".cache" / "ms-playwright")
        raise AssertionError(f"No preinstalled Chromium was found in {location}")
    return {"headless": True, "executable_path": str(unique[-1])}


def evidence_directory() -> Path:
    configured = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    directory = (
        Path(configured).expanduser().resolve()
        if configured
        else Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
        / "pdfquay-batch-split-evidence"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def first_visible(scope: Any, selectors: tuple[str, ...]) -> Locator | None:
    for selector in selectors:
        try:
            candidates = scope.locator(selector)
            for index in range(candidates.count()):
                candidate = candidates.nth(index)
                if candidate.is_visible():
                    return candidate
        except Exception:
            continue
    return None


def normalize_text(text: str) -> str:
    return text.replace("–", "-").replace("—", "-").replace("−", "-").replace("－", "-")


def select_batch_tool(page: Page) -> None:
    tab = first_visible(page, BATCH_TAB_SELECTORS)
    if tab is None:
        tabs = page.locator(".tool-tab")
        for index in range(tabs.count()):
            candidate = tabs.nth(index)
            text = candidate.inner_text().strip()
            if any(term in text for term in ("批量拆分", "按页数分卷", "固定页数", "批量分卷")):
                tab = candidate
                break
    if tab is None:
        split_tab = first_visible(page, (".tool-tab[data-tool='split']",))
        has_batch_controls = page.locator(",".join(BATCH_SIZE_SELECTORS)).count() > 0
        if split_tab is not None and has_batch_controls:
            tab = split_tab
    if tab is None:
        tabs = [
            page.locator(".tool-tab").nth(index).inner_text()
            for index in range(page.locator(".tool-tab").count())
        ]
        raise AssertionError(f"No batch split tool was found; visible tabs: {tabs}")
    tab.click()
    page.wait_for_timeout(100)

    for selector in BATCH_MODE_SELECTORS:
        candidates = page.locator(selector)
        for index in range(candidates.count()):
            candidate = candidates.nth(index)
            try:
                if candidate.is_checked():
                    continue
                candidate.check(force=True)
                page.wait_for_timeout(100)
                break
            except Exception:
                continue
        else:
            continue
        break

    if first_visible(page, BATCH_SIZE_SELECTORS) is not None:
        return

    for index in range(page.locator("label").count()):
        label = page.locator("label").nth(index)
        try:
            text = label.inner_text().strip()
            if not any(term in text for term in ("按页数分卷", "固定页数", "批量分卷")):
                continue
            label.click()
            page.wait_for_timeout(100)
            if first_visible(page, BATCH_SIZE_SELECTORS) is not None:
                return
        except Exception:
            continue

    for index in range(page.locator("button").count()):
        button = page.locator("button").nth(index)
        try:
            text = button.inner_text().strip()
            if not any(term in text for term in ("按页数分卷", "固定页数", "批量分卷")):
                continue
            button.click()
            page.wait_for_timeout(100)
            if first_visible(page, BATCH_SIZE_SELECTORS) is not None:
                return
        except Exception:
            continue


def batch_panel(page: Page) -> Locator | None:
    panel = first_visible(page, BATCH_PANEL_SELECTORS)
    if panel is not None:
        return panel
    size_input = first_visible(page, BATCH_SIZE_SELECTORS)
    if size_input is None:
        return None
    ancestor = size_input.locator("xpath=ancestor::*[@data-tool-panel][1]")
    if ancestor.count():
        return ancestor
    ancestor = size_input.locator("xpath=ancestor::section[1]")
    return ancestor if ancestor.count() else None


def wait_for_batch_input(page: Page, timeout: float = 30) -> Locator:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        panel = batch_panel(page)
        input_scope = panel if panel is not None else page
        candidate = first_visible(input_scope, BATCH_SIZE_SELECTORS)
        if candidate is not None:
            try:
                if candidate.is_enabled():
                    return candidate
            except Exception:
                pass
        page.wait_for_timeout(100)
    raise AssertionError("The batch pages-per-file input did not become enabled")


def wait_for_page_ready(page: Page, expected_count: int, timeout: float = 30) -> None:
    page.wait_for_function(
        """count => {
          const countNode = document.querySelector('#page-count');
          const countText = countNode?.textContent || '';
          const countMatches = new RegExp(`(^|\\D)${count}(?!\\d)`).test(countText);
          const preview = document.querySelectorAll('#page-wrap .preview-image, .preview-image').length;
          return countMatches && preview > 0;
        }""",
        expected_count,
        timeout=timeout * 1000,
    )


def range_container(page: Page, panel: Locator | None) -> Locator:
    scope = panel if panel is not None else page
    container = first_visible(scope, BATCH_RANGE_SELECTORS)
    if container is not None:
        return container
    if panel is not None:
        return panel
    raise AssertionError("The batch range list was not found")


def assert_displayed_ranges(container: Locator, expected: list[tuple[int, int]]) -> str:
    text = container.inner_text()
    normalized = normalize_text(text)
    actual_ranges = [
        (int(first), int(last))
        for first, last in re.findall(r"(?<!\d)(\d+)\s*-\s*(\d+)(?!\d)", normalized)
    ]
    expected_ranges = [(first, last) for first, last in expected if first != last]
    assert actual_ranges == expected_ranges, (text, actual_ranges, expected_ranges)
    for page in (first for first, last in expected if first == last):
        assert re.search(rf"(?<!\d){page}(?!\d)", normalized), (text, page)
    return text


def validation_text(input_locator: Locator, panel: Locator | None) -> str:
    scope = panel if panel is not None else input_locator
    texts: list[str] = []
    described_by = input_locator.get_attribute("aria-describedby") or ""
    for element_id in described_by.split():
        if "error" in element_id.lower():
            candidate = input_locator.page.locator(f"#{element_id}")
            if candidate.count() and candidate.first.is_visible():
                texts.append(candidate.first.inner_text())
    for selector in BATCH_ERROR_SELECTORS:
        candidate = first_visible(scope, (selector,))
        if candidate is not None:
            value = candidate.inner_text().strip()
            if value:
                texts.append(value)
    return " ".join(dict.fromkeys(texts)).strip()


def download_button(page: Page, panel: Locator | None) -> Locator:
    scope = panel if panel is not None else page
    button = first_visible(scope, BATCH_DOWNLOAD_SELECTORS)
    if button is not None:
        return button
    for index in range(scope.locator("button").count()):
        candidate = scope.locator("button").nth(index)
        text = candidate.inner_text().strip()
        if "下载" in text and any(term in text for term in ("ZIP", "分卷", "拆分", "批量")):
            if candidate.is_visible():
                return candidate
    raise AssertionError("The batch ZIP download button was not found")


def assert_invalid_input(
    page: Page,
    input_locator: Locator,
    panel: Locator | None,
    button: Locator,
    value: str,
) -> str:
    input_locator.fill(value)
    input_locator.press("Tab")
    deadline = time.monotonic() + 5
    error = ""
    while time.monotonic() < deadline:
        error = validation_text(input_locator, panel)
        aria_invalid = input_locator.get_attribute("aria-invalid")
        disabled = button.is_disabled() or button.get_attribute("aria-disabled") == "true"
        if error and disabled and (aria_invalid is None or aria_invalid.lower() == "true"):
            break
        page.wait_for_timeout(100)
    assert re.search(r"[\u4e00-\u9fff]", error), (value, error)
    aria_invalid = input_locator.get_attribute("aria-invalid")
    if aria_invalid is not None:
        assert aria_invalid.lower() == "true", (value, aria_invalid, error)
    assert button.is_disabled() or button.get_attribute("aria-disabled") == "true", value
    return error


def save_browser_download(page: Page, button: Locator, path: Path) -> None:
    assert button.is_enabled(), "The batch ZIP download button is disabled for valid input"
    with page.expect_download(timeout=30_000) as download_event:
        button.click()
    download_event.value.save_as(path)
    assert path.is_file() and path.stat().st_size > 0, path


def inspect_archive(
    archive_path: Path,
    source_name: str,
    expected_groups: list[list[int]],
    source_details: PdfDetails,
) -> None:
    base_name = Path(source_name).stem
    expected_names = [
        f"{base_name}_{index:02d}_{pages[0]}-{pages[-1]}.pdf"
        for index, pages in enumerate(expected_groups, start=1)
    ]
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist() == expected_names, archive.namelist()
        for member_name, expected_pages in zip(expected_names, expected_groups, strict=True):
            assert_pdf_group(archive.read(member_name), expected_pages, source_details)


def run_browser_flow(
    url: str,
    source: Path,
    one_page_source: Path,
    evidence: Path,
) -> tuple[Path, Path, Path, list[str]]:
    browser_errors: list[str] = []
    seven_page_zip = evidence / "batch-seven-pages.zip"
    seven_page_one_batch_zip = evidence / "batch-seven-pages-one-file.zip"
    one_page_zip = evidence / "batch-one-page.zip"
    diagnostics_path = evidence / "browser-diagnostics.txt"
    seven_page_zip.unlink(missing_ok=True)
    seven_page_one_batch_zip.unlink(missing_ok=True)
    one_page_zip.unlink(missing_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**browser_launch_options(playwright))
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.on(
                "console",
                lambda message: browser_errors.append(f"console.{message.type}: {message.text}")
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))
            page.on(
                "response",
                lambda response: browser_errors.append(
                    f"HTTP {response.status}: {response.url}"
                )
                if response.status >= 500
                else None,
            )
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                select_batch_tool(page)
                file_input = page.locator("#file-input")
                file_input.set_input_files(source)
                input_locator = wait_for_batch_input(page)
                wait_for_page_ready(page, PAGE_COUNT)
                panel = batch_panel(page)
                container = range_container(page, panel)
                button = download_button(page, panel)

                input_locator.fill(str(PAGES_PER_FILE))
                input_locator.press("Tab")
                page.wait_for_timeout(100)
                assert_displayed_ranges(container, [(1, 3), (4, 6), (7, 7)])
                page.screenshot(path=str(evidence / "batch-seven-pages-valid.png"), full_page=True)

                input_locator.fill(str(PAGE_COUNT + 1))
                input_locator.press("Tab")
                page.wait_for_timeout(100)
                assert_displayed_ranges(container, [(1, PAGE_COUNT)])
                page.screenshot(
                    path=str(evidence / "batch-seven-pages-one-file.png"), full_page=True
                )
                save_browser_download(page, button, seven_page_one_batch_zip)

                invalid_errors = []
                for invalid_value in ("0", "-1", "1.5"):
                    invalid_errors.append(
                        assert_invalid_input(page, input_locator, panel, button, invalid_value)
                    )
                (evidence / "batch-invalid-values.txt").write_text(
                    "\n".join(invalid_errors) + "\n", encoding="utf-8"
                )
                page.screenshot(path=str(evidence / "batch-invalid.png"), full_page=True)

                input_locator.fill(str(PAGES_PER_FILE))
                input_locator.press("Tab")
                page.wait_for_timeout(100)
                assert_displayed_ranges(container, [(1, 3), (4, 6), (7, 7)])
                save_browser_download(page, button, seven_page_zip)

                file_input.set_input_files(one_page_source)
                input_locator = wait_for_batch_input(page)
                wait_for_page_ready(page, 1)
                panel = batch_panel(page)
                container = range_container(page, panel)
                button = download_button(page, panel)
                input_locator.fill("10")
                input_locator.press("Tab")
                page.wait_for_timeout(100)
                assert_displayed_ranges(container, [(1, 1)])
                page.screenshot(path=str(evidence / "batch-one-page-valid.png"), full_page=True)
                save_browser_download(page, button, one_page_zip)
            finally:
                context.close()
                browser.close()
    finally:
        diagnostics_path.write_text(
            "\n".join(browser_errors) + ("\n" if browser_errors else ""), encoding="utf-8"
        )
    if browser_errors:
        raise AssertionError("Browser errors or HTTP 5xx:\n" + "\n".join(browser_errors))
    return seven_page_zip, seven_page_one_batch_zip, one_page_zip, browser_errors


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    evidence = evidence_directory()

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-batch-split-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        source = root / "smoke-batch-source.pdf"
        one_page_source = root / "smoke-batch-one-page.pdf"
        create_pdf(source)
        create_pdf(one_page_source, page_count=1)
        source_bytes = source.read_bytes()
        one_page_bytes = one_page_source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).hexdigest()
        one_page_hash = hashlib.sha256(one_page_bytes).hexdigest()
        source_details = inspect_pdf(source_bytes)
        one_page_details = inspect_pdf(one_page_bytes)
        assert source_details.markers == list(range(1, PAGE_COUNT + 1))
        assert source_details.rotations == SOURCE_ROTATIONS

        environment["TMPDIR"] = str(server_temporary)
        service = start_service(environment)
        service_log = evidence / "service.log"
        try:
            url = service.wait_url()
            seven_zip, one_batch_zip, one_zip, browser_errors = run_browser_flow(
                url, source, one_page_source, evidence
            )
            inspect_archive(
                seven_zip,
                source.name,
                [[1, 2, 3], [4, 5, 6], [7]],
                source_details,
            )
            inspect_archive(
                one_batch_zip,
                source.name,
                [list(range(1, PAGE_COUNT + 1))],
                source_details,
            )
            inspect_archive(one_zip, one_page_source.name, [[1]], one_page_details)
        finally:
            service.stop()
            service_log.write_text("".join(service.lines), encoding="utf-8")

        assert source.read_bytes() == source_bytes
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        assert one_page_source.read_bytes() == one_page_bytes
        assert hashlib.sha256(one_page_source.read_bytes()).hexdigest() == one_page_hash
        assert not any(server_temporary.iterdir()), list(server_temporary.iterdir())

    (evidence / "verification.txt").write_text(
        "Seven-page source batches: 3/3/1\n"
        "Seven-page source with oversized batch: 7\n"
        "One-page source with oversized batch: 1\n"
        "Rejected values: 0, -1, 1.5\n"
        f"Seven-page source SHA-256 unchanged: {source_hash}\n"
        f"One-page source SHA-256 unchanged: {one_page_hash}\n",
        encoding="utf-8",
    )

    service_lines = service_log.read_text(encoding="utf-8").splitlines()
    print("PDFQuay fixed-count batch-split browser smoke test passed")
    print("Browser verified 7 pages at 3/page and 8/page, invalid values, and 1 page at 10/page")
    print("ZIP verified 3/3/1 and 7/1 member counts, page content, rotations, media boxes, and crop boxes")
    print(f"Downloaded seven-page ZIP saved to {seven_zip}")
    print(f"Downloaded oversized-batch ZIP saved to {one_batch_zip}")
    print(f"Downloaded one-page ZIP saved to {one_zip}")
    print(f"Screenshots and diagnostics saved under {evidence}")
    print(f"Service log saved to {service_log} ({len(service_lines)} lines)")
    print(f"Source SHA-256 unchanged: {source_hash}; one-page source: {one_page_hash}")
    print("Browser console.error, pageerror, HTTP 5xx: 0")


if __name__ == "__main__":
    main()
