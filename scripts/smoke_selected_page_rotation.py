"""Run the selected-page rotation flow in a real browser.

The smoke test starts the local Flask service when ``--launch`` is supplied,
uploads a generated PDF through the web UI, exports selected-page rotations at
90, 180, and 270 degrees, and checks each download with :mod:`pypdf`.

Playwright is intentionally imported only when the smoke test runs.  The
application itself does not need a browser dependency for its normal tests.
Run this script in an environment that already provides Playwright and a
browser executable::

    python scripts/smoke_selected_page_rotation.py --launch
"""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import pymupdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "http://127.0.0.1:8000"
DEFAULT_SCREENSHOTS = ROOT / "screenshots" / "selected-page-rotation"
INITIAL_ROTATIONS = (0, 90, 180, 270)
MARKERS = tuple(f"ROTATION-SMOKE-PAGE-{number}" for number in range(1, 5))
ROTATION_CASES = (
    ("single-90", "2", "90", (0, 180, 180, 270), 2),
    ("multiple-180", "2,4", "180", (0, 270, 180, 90), 2),
    ("multiple-270", "1,3", "270", (270, 90, 90, 270), 1),
)


def create_fixture(path: Path) -> None:
    """Create four searchable pages with distinct existing rotations."""

    with pymupdf.open() as document:
        for marker, rotation in zip(MARKERS, INITIAL_ROTATIONS, strict=True):
            page = document.new_page(width=612, height=792)
            page.insert_text((72, 120), marker, fontsize=24)
            page.insert_text((72, 160), "Selected-page rotation browser smoke test", fontsize=12)
            page.draw_rect((72, 220, 300, 360), color=(0.1, 0.35, 0.7), fill=(0.85, 0.9, 1))
            page.set_rotation(rotation)
        document.save(path)


def page_rotation(page: object) -> int:
    """Return a pypdf page's effective rotation as a normalized integer."""

    value = getattr(page, "rotation", None)
    if value is None:
        value = page.get("/Rotate", 0)  # type: ignore[union-attr]
    return int(value or 0) % 360


def validate_download(
    source: Path,
    output: Path,
    expected_rotations: tuple[int, ...],
) -> None:
    """Check source and output page counts, rotations, content, and page boxes."""

    source_reader = PdfReader(str(source))
    output_reader = PdfReader(str(output))
    if len(source_reader.pages) != len(MARKERS):
        raise AssertionError(
            f"Fixture has {len(source_reader.pages)} pages, expected {len(MARKERS)}"
        )
    if len(output_reader.pages) != len(expected_rotations):
        raise AssertionError(
            f"Downloaded PDF has {len(output_reader.pages)} pages, expected {len(expected_rotations)}"
        )

    actual_rotations = []
    for index, (source_page, output_page, initial_rotation, expected_rotation, marker) in enumerate(
        zip(
            source_reader.pages,
            output_reader.pages,
            INITIAL_ROTATIONS,
            expected_rotations,
            MARKERS,
            strict=True,
        ),
        start=1,
    ):
        source_rotation = page_rotation(source_page)
        if source_rotation != initial_rotation:
            raise AssertionError(
                f"fixture page {index} rotation is {source_rotation}, expected {initial_rotation}"
            )

        actual_rotation = page_rotation(output_page)
        if actual_rotation != expected_rotation % 360:
            raise AssertionError(
                f"page {index} rotation is {actual_rotation}, expected {expected_rotation % 360}"
            )
        actual_rotations.append(actual_rotation)
        source_text = source_page.extract_text() or ""
        output_text = output_page.extract_text() or ""
        if output_text != source_text:
            raise AssertionError(f"page {index} text content changed during rotation")
        for label, page in (("source", source_page), ("downloaded", output_page)):
            if marker not in (page.extract_text() or ""):
                raise AssertionError(f"page {index} {label} PDF lost marker {marker!r}")
        for box_name in ("mediabox", "cropbox"):
            source_box = tuple(float(value) for value in getattr(source_page, box_name))
            output_box = tuple(float(value) for value in getattr(output_page, box_name))
            if source_box != output_box:
                raise AssertionError(f"page {index} {box_name} changed during rotation")

    print(
        f"pypdf verified {output.name}: pages={len(output_reader.pages)}, "
        f"rotations={actual_rotations}, text/order/page boxes unchanged"
    )


def free_port() -> int:
    """Reserve an available TCP port for the short-lived Flask process."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.bind(("127.0.0.1", 0))
        return int(connection.getsockname()[1])


def wait_for_service(url: str, process: subprocess.Popen[str], timeout: float = 15) -> None:
    """Wait until the launched service answers its index route."""

    deadline = time.monotonic() + timeout
    last_error = "service did not answer"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            output = process.stdout.read() if process.stdout else ""
            raise RuntimeError(
                f"pdfquay service exited with status {process.returncode}: {output.strip()}"
            )
        try:
            with urllib.request.urlopen(url, timeout=0.75) as response:
                if response.status == 200:
                    return
                last_error = f"HTTP {response.status}"
        except (OSError, urllib.error.URLError) as error:
            last_error = str(error)
        time.sleep(0.1)
    raise TimeoutError(f"timed out waiting for {url}: {last_error}")


def launch_service(server_temp: Path) -> tuple[subprocess.Popen[str], str]:
    """Start the actual ``pdfquay serve`` entry point on a free local port."""

    port = free_port()
    environment = os.environ.copy()
    environment["TMPDIR"] = str(server_temp)
    environment["PYTHONUNBUFFERED"] = "1"
    process = subprocess.Popen(
        [sys.executable, "-m", "pdfquay", "serve", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        wait_for_service(url, process)
    except Exception:
        process.terminate()
        process.wait(timeout=5)
        raise
    return process, url


def screenshot(page: object, directory: Path, name: str) -> None:
    """Save a full-page screenshot and keep it after the smoke run."""

    directory.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(directory / f"{name}.png"), full_page=True)  # type: ignore[union-attr]


def select_rotation_tool(page: object) -> None:
    """Open the rotation tool using its stable data attribute."""

    tab = page.locator('[data-tool="rotate"]')  # type: ignore[union-attr]
    if tab.count() == 0:
        tab = page.get_by_role("button", name="旋转页面")  # type: ignore[union-attr]
    tab.first.click()
    page.locator("#rotate-pages").wait_for(state="visible")  # type: ignore[union-attr]


def set_rotation_options(page: object, pages: str, angle: str = "90") -> None:
    """Fill the range and angle controls exposed by the rotation panel."""

    page.locator("#rotate-pages").fill(pages)  # type: ignore[union-attr]
    angle_control = page.locator(f'input[name="rotate-angle"][value="{angle}"]')  # type: ignore[union-attr]
    angle_control.locator("xpath=..").click()


def navigate_to_page(page: object, page_number: int) -> None:
    """Use the visible pager to display the first page selected for rotation."""

    page_label = page.locator("#page-label")  # type: ignore[union-attr]
    current_label = page_label.inner_text()
    match = re.search(r"第\s*(\d+)\s*页", current_label)
    if match is None:
        raise AssertionError(f"could not read current page from {current_label!r}")
    current_page = int(match.group(1))
    while current_page < page_number:
        page.locator("#next").click()  # type: ignore[union-attr]
        current_page += 1
    while current_page > page_number:
        page.locator("#prev").click()  # type: ignore[union-attr]
        current_page -= 1


def upload_and_wait(page: object, fixture: Path) -> None:
    """Upload through the file chooser and wait for the page count to load."""

    page.locator("#file-input").set_input_files(str(fixture))  # type: ignore[union-attr]
    page.wait_for_function(
        """() => {
          const count = document.querySelector('#page-count')?.textContent || '';
          return /4\\s*页/.test(count) || /4\\s*pages?/i.test(count);
        }"""
    )
    page.wait_for_function(
        """() => {
          const image = document.querySelector('#page-wrap img.preview-image');
          return image?.complete && image.naturalWidth > 0;
        }"""
    )


def download_case(
    page: object,
    destination: Path,
    pages: str,
    angle: str,
    first_page: int,
    screenshots: Path,
    case_name: str,
) -> None:
    """Perform one UI export and save its browser download."""

    set_rotation_options(page, pages, angle)
    navigate_to_page(page, first_page)
    page.wait_for_function(
        """(expectedStatus) => {
          const status = document.querySelector('#status')?.textContent || '';
          const image = document.querySelector('#page-wrap img.preview-image');
          return status.includes(expectedStatus) && image?.complete && image.naturalWidth > 0;
        }""",
        arg=f"第 {first_page} 页预览已顺时针旋转 {angle}°",
    )
    screenshot(page, screenshots, f"options-{case_name}")
    download_button = page.locator("#rotate-download")
    download_button.wait_for(state="visible")
    if download_button.is_disabled():
        raise AssertionError("rotation download button stayed disabled after selecting pages")
    with page.expect_download(timeout=20_000) as download_info:  # type: ignore[union-attr]
        download_button.click()
    download = download_info.value
    download.save_as(str(destination))
    screenshot(page, screenshots, f"downloaded-{case_name}")


def run_browser(base_url: str, fixture: Path, work_dir: Path, screenshots: Path, browser_name: str, headed: bool) -> None:
    """Run selected-page browser cases for every supported rotation angle."""

    os.environ.setdefault(
        "PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache" / "ms-playwright")
    )
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as error:
        raise RuntimeError(
            "This smoke test needs Playwright and an installed Chromium executable."
        ) from error

    source_bytes = fixture.read_bytes()
    source_hash = hashlib.sha256(source_bytes).digest()

    with sync_playwright() as playwright:
        browser_type = getattr(playwright, browser_name)
        browser = browser_type.launch(headless=not headed)
        try:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            try:
                page.goto(base_url, wait_until="networkidle")
                upload_and_wait(page, fixture)
                screenshot(page, screenshots, "uploaded")
                select_rotation_tool(page)
                screenshot(page, screenshots, "rotation-tool")

                for case_name, page_specification, angle, rotations, first_page in ROTATION_CASES:
                    output = work_dir / f"{case_name}.pdf"
                    download_case(
                        page,
                        output,
                        page_specification,
                        angle,
                        first_page,
                        screenshots,
                        case_name,
                    )
                    validate_download(fixture, output, rotations)
            except Exception:
                screenshot(page, screenshots, "failure")
                raise
            finally:
                context.close()
        finally:
            browser.close()

    if fixture.read_bytes() != source_bytes:
        raise AssertionError("the source PDF bytes changed during browser operations")
    if hashlib.sha256(fixture.read_bytes()).digest() != source_hash:
        raise AssertionError("the source PDF hash changed during browser operations")
    print("source PDF bytes and SHA-256 unchanged")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--launch",
        action="store_true",
        help="start `python -m pdfquay serve` on a temporary local port",
    )
    parser.add_argument("--url", default=DEFAULT_URL, help=f"running pdfquay URL (default: {DEFAULT_URL})")
    parser.add_argument(
        "--browser",
        choices=("chromium", "firefox", "webkit"),
        default="chromium",
        help="Playwright browser engine (default: chromium)",
    )
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument(
        "--screenshots-dir",
        type=Path,
        default=DEFAULT_SCREENSHOTS,
        help=f"directory for retained screenshots (default: {DEFAULT_SCREENSHOTS})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    server: subprocess.Popen[str] | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="pdfquay-rotation-smoke-") as temporary:
            temporary_root = Path(temporary)
            fixture = temporary_root / "rotation-fixture.pdf"
            create_fixture(fixture)
            if args.launch:
                server_temp = temporary_root / "server-tmp"
                server_temp.mkdir()
                server, base_url = launch_service(server_temp)
            else:
                base_url = args.url.rstrip("/")
            run_browser(
                base_url,
                fixture,
                temporary_root,
                args.screenshots_dir,
                args.browser,
                args.headed,
            )
    except Exception as error:
        print(f"selected-page rotation smoke failed: {error}", file=sys.stderr)
        return 1
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
    print(f"selected-page rotation smoke passed; screenshots: {args.screenshots_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
