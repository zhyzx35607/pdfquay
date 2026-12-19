"""Exercise fixed-count PDF batch splitting through a real browser session."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import pymupdf
from playwright.sync_api import Locator, Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 7
PAGES_PER_FILE = 3
SOURCE_ROTATIONS = [0, 90, 180, 270, 0, 90, 180]

BATCH_TAB = ".tool-tab[data-tool='split']"
BATCH_MODE = "input[name='split-mode'][value='fixed']"
BATCH_SIZE = "#pages-per-file"
BATCH_RANGES = "#batch-ranges"
BATCH_DOWNLOAD = "#download-batch-split"
BATCH_PANEL = "[data-tool-panel='split']"
BATCH_ERROR = "#batch-size-error"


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


def normalize_text(text: str) -> str:
    return text.replace("–", "-").replace("—", "-").replace("−", "-").replace("－", "-")


def select_batch_tool(page: Page) -> None:
    tab = page.locator(BATCH_TAB)
    tab_count = tab.count()
    assert tab_count == 1, f"Expected one fixed-count split tab, found {tab_count}"
    tab.click()
    fixed_mode = page.locator(BATCH_MODE)
    fixed_mode_count = fixed_mode.count()
    assert fixed_mode_count == 1, f"Expected one fixed-count radio, found {fixed_mode_count}"
    if not fixed_mode.is_checked():
        fixed_mode.check()
    assert page.locator(BATCH_SIZE).is_visible()


def batch_panel(page: Page) -> Locator:
    panel = page.locator(BATCH_PANEL)
    assert panel.count() == 1, f"Expected one split panel, found {panel.count()}"
    return panel


def wait_for_batch_input(page: Page, timeout: float = 30) -> Locator:
    page.wait_for_function(
        """() => {
          const input = document.querySelector('#pages-per-file');
          return input && !input.disabled;
        }""",
        timeout=timeout * 1000,
    )
    return page.locator(BATCH_SIZE)


def wait_for_page_ready(page: Page, expected_count: int, timeout: float = 30) -> None:
    page.wait_for_function(
        """count => {
          const countNode = document.querySelector('#page-count');
          const countText = countNode?.textContent || '';
          const countMatches = new RegExp(`(^|\\D)${count}(?!\\d)`).test(countText);
          const preview = document.querySelector('#page-wrap img.preview-image');
          return countMatches
            && preview?.complete
            && preview.naturalWidth > 0
            && preview.naturalHeight > 0;
        }""",
        arg=expected_count,
        timeout=timeout * 1000,
    )


def range_container(panel: Locator) -> Locator:
    container = panel.locator(BATCH_RANGES)
    assert container.count() == 1, f"Expected one batch range list, found {container.count()}"
    return container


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


def validation_text(panel: Locator) -> str:
    error = panel.locator(BATCH_ERROR)
    return error.inner_text().strip() if error.is_visible() else ""


def download_button(panel: Locator) -> Locator:
    button = panel.locator(BATCH_DOWNLOAD)
    assert button.count() == 1, f"Expected one batch ZIP button, found {button.count()}"
    return button


def assert_invalid_input(
    page: Page,
    input_locator: Locator,
    panel: Locator,
    button: Locator,
    value: str,
) -> str:
    input_locator.fill(value)
    input_locator.press("Tab")
    deadline = time.monotonic() + 5
    error = ""
    while time.monotonic() < deadline:
        error = validation_text(panel)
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
    extracted_directory: Path | None = None,
) -> None:
    base_name = Path(source_name).stem
    expected_names = [
        f"{base_name}_{index:02d}_{pages[0]}-{pages[-1]}.pdf"
        for index, pages in enumerate(expected_groups, start=1)
    ]
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist() == expected_names, archive.namelist()
        assert all(Path(member_name).name == member_name for member_name in expected_names)
        for member_name, expected_pages in zip(expected_names, expected_groups, strict=True):
            assert_pdf_group(archive.read(member_name), expected_pages, source_details)
        if extracted_directory is not None:
            shutil.rmtree(extracted_directory, ignore_errors=True)
            extracted_directory.mkdir(parents=True)
            archive.extractall(extracted_directory, members=expected_names)
            for member_name, expected_pages in zip(expected_names, expected_groups, strict=True):
                extracted_pdf = extracted_directory / member_name
                assert extracted_pdf.is_file(), extracted_pdf
                assert_pdf_group(extracted_pdf.read_bytes(), expected_pages, source_details)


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
        with short_playwright_tmpdir(), sync_playwright() as playwright:
            launch_options = browser_launch_options(playwright)
            browser = playwright.chromium.launch(**launch_options)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.on(
                "console",
                lambda message: browser_errors.append(
                    f"console.{message.type}: {message.text}"
                )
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
                input_locator.fill(str(PAGES_PER_FILE))
                input_locator.press("Tab")
                wait_for_page_ready(page, PAGE_COUNT)
                panel = batch_panel(page)
                container = range_container(panel)
                button = download_button(panel)

                page.wait_for_timeout(100)
                assert_displayed_ranges(container, [(1, 3), (4, 6), (7, 7)])
                page.screenshot(
                    path=str(evidence / "batch-seven-pages-valid.png"), full_page=True
                )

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
                input_locator.fill("10")
                input_locator.press("Tab")
                wait_for_page_ready(page, 1)
                panel = batch_panel(page)
                container = range_container(panel)
                button = download_button(panel)
                page.wait_for_timeout(100)
                assert_displayed_ranges(container, [(1, 1)])
                page.screenshot(
                    path=str(evidence / "batch-one-page-valid.png"), full_page=True
                )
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
        source = evidence / "smoke-batch-source.pdf"
        one_page_source = evidence / "smoke-batch-one-page.pdf"
        source.unlink(missing_ok=True)
        one_page_source.unlink(missing_ok=True)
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
                evidence / "extracted-seven-page-zip",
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

    extracted_directory = evidence / "extracted-seven-page-zip"
    extracted_names = [
        f"{source.stem}_01_1-3.pdf",
        f"{source.stem}_02_4-6.pdf",
        f"{source.stem}_03_7-7.pdf",
    ]
    extracted_verification = []
    for member_name in extracted_names:
        details = inspect_pdf((extracted_directory / member_name).read_bytes())
        extracted_verification.append(
            f"{member_name}: {len(details.markers)} pages; markers={details.markers}"
        )

    (evidence / "verification.txt").write_text(
        "Web UI upload and batch ZIP download: passed\n"
        "Seven-page source split at 3 pages per file: 3/3/1\n"
        "Downloaded ZIP extracted to: extracted-seven-page-zip/\n"
        "Extracted PDF content checks:\n"
        + "\n".join(extracted_verification)
        + "\nSeven-page source with oversized batch: 7\n"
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
    print(f"Seven-page ZIP extracted and independently verified at {extracted_directory}")
    print(f"Downloaded seven-page ZIP saved to {seven_zip}")
    print(f"Downloaded oversized-batch ZIP saved to {one_batch_zip}")
    print(f"Downloaded one-page ZIP saved to {one_zip}")
    print(f"Screenshots and diagnostics saved under {evidence}")
    print(f"Service log saved to {service_log} ({len(service_lines)} lines)")
    print(f"Source SHA-256 unchanged: {source_hash}; one-page source: {one_page_hash}")
    print("Browser console.error, pageerror, HTTP 5xx: 0")


if __name__ == "__main__":
    main()
