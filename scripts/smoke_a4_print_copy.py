"""Verify A4 print-copy output through the local browser application."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import select
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import pymupdf
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
MARKER_SIDES = ("TL", "TR", "BL", "BR", "T", "R", "B", "L")
MARKER_PATTERN = re.compile(r"PDFQUAY-A4-P(\d+)-(TL|TR|BL|BR|T|R|B|L)")
POINTS_PER_MM = 72 / 25.4
A4_WIDTH = 210 * POINTS_PER_MM
A4_HEIGHT = 297 * POINTS_PER_MM
GEOMETRY_TOLERANCE = 1.5


@dataclass(frozen=True)
class FixturePage:
    width: float
    height: float
    crop_box: tuple[float, float, float, float]
    rotation: int
    anchors: dict[str, tuple[float, float]]


def fixture_pages() -> list[FixturePage]:
    specifications = (
        (500.0, 700.0, (32.0, 28.0, 468.0, 672.0), 0),
        (720.0, 480.0, (34.0, 26.0, 686.0, 454.0), 0),
        (460.0, 700.0, (26.0, 34.0, 434.0, 666.0), 90),
    )
    pages: list[FixturePage] = []
    for width, height, crop_box, rotation in specifications:
        left, bottom, right, top = crop_box
        center_x = (left + right) / 2
        center_y = (bottom + top) / 2
        anchors = {
            "TL": (left + 8, top - 15),
            "TR": (right - 95, top - 15),
            "BL": (left + 8, bottom + 9),
            "BR": (right - 95, bottom + 9),
            "T": (center_x - 15, top - 15),
            "R": (right - 95, center_y),
            "B": (center_x - 15, bottom + 9),
            "L": (left + 8, center_y),
        }
        pages.append(FixturePage(width, height, crop_box, rotation, anchors))
    return pages


def create_pdf(path: Path) -> list[FixturePage]:
    """Create mixed-size pages with edge markers and nonzero CropBox origins."""
    specifications = fixture_pages()
    with pymupdf.open() as document:
        for page_number, specification in enumerate(specifications, start=1):
            page = document.new_page(
                width=specification.width,
                height=specification.height,
            )
            for side in MARKER_SIDES:
                marker = f"PDFQUAY-A4-P{page_number}-{side}"
                x, pdf_y = specification.anchors[side]
                page.insert_text(
                    (x, specification.height - pdf_y),
                    marker,
                    fontsize=7,
                    fontname="helv",
                )

        initial_pdf = document.tobytes(garbage=4, deflate=True)

    reader = PdfReader(io.BytesIO(initial_pdf))
    writer = PdfWriter()
    for source_page, specification in zip(reader.pages, specifications, strict=True):
        page = writer.add_page(source_page)
        page.cropbox = RectangleObject(specification.crop_box)
        if specification.rotation:
            page.rotate(specification.rotation)
    with path.open("wb") as stream:
        writer.write(stream)
    return specifications


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    if process.stdout is None:
        raise AssertionError("The service has no captured output")

    deadline = time.monotonic() + 15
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
        "The local service did not report its URL "
        f"(exit code: {process.poll()}): {output}"
    )


def browser_launch_options(playwright: object) -> dict[str, object]:
    """Use the installed Playwright browser, with a cache-path fallback."""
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
        raise AssertionError(f"No preinstalled Chromium was found in {browser_cache}")
    return {"headless": True, "executable_path": str(cached_executables[-1])}


def fit_geometry(
    specification: FixturePage,
    target_size: tuple[float, float],
) -> tuple[float, float, float, float, float, float]:
    """Return scale, centered offsets, and the rotated visible dimensions."""
    left, bottom, right, top = specification.crop_box
    crop_width = right - left
    crop_height = top - bottom
    if specification.rotation % 180:
        visible_width, visible_height = crop_height, crop_width
    else:
        visible_width, visible_height = crop_width, crop_height

    target_width, target_height = target_size
    scale = min(target_width / visible_width, target_height / visible_height)
    offset_x = (target_width - visible_width * scale) / 2
    offset_y = (target_height - visible_height * scale) / 2
    return scale, offset_x, offset_y, visible_width, visible_height, crop_width


def expected_output_anchor(
    specification: FixturePage,
    side: str,
    target_size: tuple[float, float],
) -> tuple[float, float]:
    scale, offset_x, offset_y, _visible_width, _visible_height, crop_width = (
        fit_geometry(specification, target_size)
    )
    left, bottom, right, top = specification.crop_box
    source_x, source_y = specification.anchors[side]
    relative_x = source_x - left
    relative_y = source_y - bottom

    rotation = specification.rotation % 360
    if rotation == 0:
        visible_x, visible_y = relative_x, relative_y
    elif rotation == 90:
        visible_x, visible_y = relative_y, crop_width - relative_x
    elif rotation == 180:
        visible_x, visible_y = right - source_x, top - source_y
    elif rotation == 270:
        visible_x, visible_y = top - source_y, relative_x
    else:
        raise AssertionError(f"Unsupported fixture rotation: {rotation}")

    return offset_x + scale * visible_x, offset_y + scale * visible_y


def text_span_anchors(pdf_path: Path) -> list[dict[str, tuple[float, float]]]:
    with pymupdf.open(pdf_path) as document:
        pages: list[dict[str, tuple[float, float]]] = []
        for page in document:
            page_anchors: dict[str, tuple[float, float]] = {}
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        match = MARKER_PATTERN.fullmatch(span["text"])
                        if not match:
                            continue
                        marker = f"P{match.group(1)}-{match.group(2)}"
                        origin_x, origin_y = span["origin"]
                        page_anchors[marker] = (
                            float(origin_x),
                            float(page.rect.height - origin_y),
                        )
            pages.append(page_anchors)
    return pages


def assert_source_fixture(
    source_bytes: bytes,
    specifications: list[FixturePage],
) -> None:
    reader = PdfReader(io.BytesIO(source_bytes))
    assert len(reader.pages) == len(specifications), len(reader.pages)
    for index, (page, specification) in enumerate(
        zip(reader.pages, specifications, strict=True),
        start=1,
    ):
        actual_media = tuple(float(value) for value in page.mediabox)
        expected_media = (0.0, 0.0, specification.width, specification.height)
        assert all(
            abs(actual - expected) <= 0.1
            for actual, expected in zip(actual_media, expected_media, strict=True)
        ), (index, actual_media, expected_media)
        actual_crop = tuple(float(value) for value in page.cropbox)
        assert all(
            abs(actual - expected) <= 0.1
            for actual, expected in zip(
                actual_crop,
                specification.crop_box,
                strict=True,
            )
        ), (index, actual_crop, specification.crop_box)
        assert int(page.rotation or 0) == specification.rotation, (
            index,
            page.rotation,
        )


def verify_output(
    pdf_path: Path,
    orientation: str,
    specifications: list[FixturePage],
) -> list[str]:
    target_size = (
        (A4_WIDTH, A4_HEIGHT)
        if orientation == "portrait"
        else (A4_HEIGHT, A4_WIDTH)
    )
    reader = PdfReader(pdf_path)
    assert len(reader.pages) == len(specifications), (
        orientation,
        len(reader.pages),
    )

    expected_page_markers = [
        f"PDFQUAY-A4-P{page_number}-"
        for page_number in range(1, len(specifications) + 1)
    ]
    actual_page_markers: list[str] = []
    output_details: list[str] = []
    for page_number, (page, specification) in enumerate(
        zip(reader.pages, specifications, strict=True),
        start=1,
    ):
        actual_width = float(page.mediabox.width)
        actual_height = float(page.mediabox.height)
        assert abs(actual_width - target_size[0]) <= 0.8, (
            orientation,
            page_number,
            actual_width,
            target_size[0],
        )
        assert abs(actual_height - target_size[1]) <= 0.8, (
            orientation,
            page_number,
            actual_height,
            target_size[1],
        )
        assert int(page.rotation or 0) == 0, (orientation, page_number, page.rotation)

        crop = tuple(float(value) for value in page.cropbox)
        assert all(
            abs(actual - expected) <= 0.8
            for actual, expected in zip(
                crop,
                (0.0, 0.0, target_size[0], target_size[1]),
                strict=True,
            )
        ), (orientation, page_number, crop, target_size)

        text = page.extract_text() or ""
        markers = MARKER_PATTERN.findall(text)
        expected_markers = [
            (str(page_number), side)
            for side in MARKER_SIDES
        ]
        assert markers == expected_markers, (
            orientation,
            page_number,
            markers,
            expected_markers,
        )
        actual_page_markers.append(f"PDFQUAY-A4-P{page_number}-")

        scale, offset_x, offset_y, visible_width, visible_height, _ = fit_geometry(
            specification,
            target_size,
        )
        transformed_corners = (
            (offset_x, offset_y),
            (offset_x + scale * visible_width, offset_y),
            (offset_x, offset_y + scale * visible_height),
            (
                offset_x + scale * visible_width,
                offset_y + scale * visible_height,
            ),
        )
        for x, y in transformed_corners:
            assert -GEOMETRY_TOLERANCE <= x <= target_size[0] + GEOMETRY_TOLERANCE, (
                orientation,
                page_number,
                "visible crop x outside target",
                x,
            )
            assert -GEOMETRY_TOLERANCE <= y <= target_size[1] + GEOMETRY_TOLERANCE, (
                orientation,
                page_number,
                "visible crop y outside target",
                y,
            )

        output_details.append(
            f"page {page_number}: A4={actual_width:.2f}x{actual_height:.2f} pt, "
            f"rotation=0, source_crop={specification.crop_box}, "
            f"fit_scale={scale:.6f}, centered_offset=({offset_x:.2f}, {offset_y:.2f}) pt, "
            "visible_crop=inside-target"
        )

    assert actual_page_markers == expected_page_markers, actual_page_markers

    actual_anchors = text_span_anchors(pdf_path)
    assert len(actual_anchors) == len(specifications), len(actual_anchors)
    for page_number, (actual, specification) in enumerate(
        zip(actual_anchors, specifications, strict=True),
        start=1,
    ):
        expected_keys = {f"P{page_number}-{side}" for side in MARKER_SIDES}
        assert set(actual) == expected_keys, (page_number, set(actual), expected_keys)
        for side in MARKER_SIDES:
            expected_x, expected_y = expected_output_anchor(
                specification,
                side,
                target_size,
            )
            actual_x, actual_y = actual[f"P{page_number}-{side}"]
            assert abs(actual_x - expected_x) <= GEOMETRY_TOLERANCE, (
                orientation,
                page_number,
                side,
                "x",
                actual_x,
                expected_x,
            )
            assert abs(actual_y - expected_y) <= GEOMETRY_TOLERANCE, (
                orientation,
                page_number,
                side,
                "y",
                actual_y,
                expected_y,
            )
        output_details.append(
            f"page {page_number}: all 8 corner/edge markers match centered-fit coordinates"
        )
    return output_details


def evidence_directory() -> Path:
    configured_directory = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    if configured_directory:
        directory = Path(configured_directory).expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    temporary_parent = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    return Path(tempfile.mkdtemp(prefix="pdfquay-a4-print-copy-", dir=temporary_parent))


def run_browser_flow(
    url: str,
    source: Path,
    evidence: Path,
    report: list[str],
) -> dict[str, list[int]]:
    browser_errors: list[str] = []
    api_responses: dict[str, list[int]] = {"portrait": [], "landscape": []}
    active_orientation = "portrait"

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(playwright))
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.on(
            "console",
            lambda message: browser_errors.append(f"console.error: {message.text}")
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))

        def capture_response(response: object) -> None:
            if urlsplit(response.url).path == "/api/a4/download":
                api_responses[active_orientation].append(response.status)
            if response.status >= 500:
                browser_errors.append(f"HTTP {response.status}: {response.url}")

        page.on("response", capture_response)

        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            page.locator('.tool-tab[data-tool="a4"]').click()
            page.locator("#file-input").set_input_files(str(source))
            page.wait_for_function(
                "document.querySelector('#download-a4').disabled === false",
                timeout=30000,
            )

            for orientation in ("portrait", "landscape"):
                active_orientation = orientation
                radio = page.locator(
                    f'input[name="a4-orientation"][value="{orientation}"]'
                )
                radio.locator("xpath=..").click()
                assert radio.is_checked(), f"The {orientation} A4 option was not selected"

                output_path = evidence / f"downloaded-a4-{orientation}.pdf"
                screenshot_path = evidence / f"a4-{orientation}-after-download.png"
                with page.expect_download(timeout=30000) as download_event:
                    page.locator("#download-a4").click()
                download = download_event.value
                expected_filename = f"A4打印副本_{source.name}"
                assert download.suggested_filename == expected_filename, (
                    orientation,
                    download.suggested_filename,
                    expected_filename,
                )
                download.save_as(output_path)
                page.wait_for_function(
                    "document.querySelector('#status').textContent.includes('已下载')",
                    timeout=30000,
                )
                page.screenshot(path=str(screenshot_path), full_page=True)
                report.append(f"browser screenshot: {screenshot_path}")
                report.append(f"download filename: {download.suggested_filename}")
                report.append(f"downloaded PDF: {output_path}")

            assert api_responses == {"portrait": [200], "landscape": [200]}, (
                "Expected one successful POST to /api/a4/download per orientation",
                api_responses,
            )
            assert not browser_errors, "Browser errors or HTTP 5xx:\n" + "\n".join(
                browser_errors
            )
        finally:
            context.close()
            browser.close()

    return api_responses


def main() -> None:
    evidence = evidence_directory()
    report_path = evidence / "verification.txt"
    report = [
        "PDFQuay A4 print-copy browser smoke evidence",
        f"evidence_directory: {evidence}",
        "fixture_pages: 3 mixed-size pages; page 3 has /Rotate 90",
        "fixture_cropboxes: nonzero origins on all pages",
        "fixture_markers: TL, TR, BL, BR, T, R, B, L on each page",
    ]

    def record(message: str) -> None:
        print(message, flush=True)
        report.append(message)
        report_path.write_text("\n".join(report) + "\n", encoding="utf-8")

    record(f"Evidence directory: {evidence}")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    try:
        with tempfile.TemporaryDirectory(
            prefix="pdfquay-a4-print-copy-",
            dir=environment.get("TMPDIR"),
        ) as temporary:
            root = Path(temporary)
            server_temporary = root / "server-temp"
            server_temporary.mkdir()
            source = root / "mixed-size-a4-fixture.pdf"
            specifications = create_pdf(source)
            source_bytes = source.read_bytes()
            source_hash = hashlib.sha256(source_bytes).hexdigest()
            assert_source_fixture(source_bytes, specifications)
            record(f"Fixture verified: {len(specifications)} pages, sha256={source_hash}")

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
                record(f"Local app started: {url}")
                api_responses = run_browser_flow(url, source, evidence, report)
                for orientation in ("portrait", "landscape"):
                    output_path = evidence / f"downloaded-a4-{orientation}.pdf"
                    assert output_path.is_file(), (
                        f"The browser did not save the {orientation} A4 PDF"
                    )
                    details = verify_output(output_path, orientation, specifications)
                    record(f"{orientation.title()} API statuses: {api_responses[orientation]}")
                    for detail in details:
                        record(f"{orientation}: {detail}")

                current_source = source.read_bytes()
                assert current_source == source_bytes, "The fixture bytes changed after upload"
                assert hashlib.sha256(current_source).hexdigest() == source_hash, (
                    "The uploaded source PDF changed"
                )
                record(f"Source unchanged: sha256={source_hash}")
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

            assert not any(server_temporary.iterdir()), "The service left temporary files"

        record("RESULT: PASS — portrait and landscape A4 browser downloads verified")
    except Exception as error:
        record(f"RESULT: FAIL — {type(error).__name__}: {error}")
        raise
    finally:
        report_path.write_text("\n".join(report) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
