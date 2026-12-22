"""通过真实浏览器端到端验证双面扫描 PDF 的交错重组。

This script intentionally owns the complete smoke flow.  It starts a temporary
PDFQuay service, drives the duplex panel with Playwright, and reads every
download with :mod:`pypdf`.  Keeping the flow here makes this command useful as
an independent acceptance check instead of making it depend on another smoke
script's implementation details.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import pymupdf
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
INVALID_COUNT_ERROR = "正反面页数不匹配：背面页数须与正面相同，或比正面少 1 页。"
MARKER_PATTERN = re.compile(r"PDFQUAY-DUPLEX-(FRONT|BACK)-PAGE-(\d+)\b")


def evidence_directory() -> Path:
    configured_directory = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    if configured_directory:
        directory = Path(configured_directory).expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        return directory
    temporary_root = os.environ.get("TMPDIR") or tempfile.gettempdir()
    return Path(
        tempfile.mkdtemp(prefix="pdfquay-duplex-reassemble-", dir=temporary_root)
    )


def page_spec(side: str, marker: int) -> dict[str, Any]:
    """Return stable dimensions and rotation for a source-page marker."""
    if side == "FRONT":
        width, height = 330 + marker * 11, 470 + marker * 13
        rotation = ((marker - 1) * 90) % 360
    else:
        width, height = 510 + marker * 17, 620 + marker * 19
        rotation = (marker % 4) * 90
    return {
        "marker": f"{side}-{marker}",
        "width": width,
        "height": height,
        "rotation": rotation,
    }


def create_pdf(path: Path, side: str, markers: tuple[int, ...]) -> None:
    with pymupdf.open() as document:
        for marker in markers:
            spec = page_spec(side, marker)
            page = document.new_page(width=spec["width"], height=spec["height"])
            page.insert_text(
                (36, 48), f"PDFQUAY-DUPLEX-{side}-PAGE-{marker}", fontsize=16
            )
            if spec["rotation"]:
                page.set_rotation(spec["rotation"])
        document.save(path)


def browser_launch_options(playwright: Any) -> dict[str, Any]:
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


def read_server_url(
    process: subprocess.Popen[bytes],
    server_lines: list[str],
    ready: threading.Event,
    url_holder: list[str],
) -> str:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if ready.wait(timeout=0.25):
            return url_holder[0]
        if process.poll() is not None:
            break
    raise AssertionError(
        "The local service did not report its URL "
        f"(exit code: {process.poll()}): {''.join(server_lines)}"
    )


def start_server_log_reader(
    process: subprocess.Popen[bytes],
) -> tuple[list[str], threading.Event, list[str], threading.Thread]:
    if process.stdout is None:
        raise AssertionError("The service has no captured output")

    lines: list[str] = []
    ready = threading.Event()
    url_holder: list[str] = []

    def read_output() -> None:
        assert process.stdout is not None
        for raw_line in iter(process.stdout.readline, b""):
            line = raw_line.decode(errors="replace")
            lines.append(line)
            if not url_holder:
                match = re.search(r"http://127\.0\.0\.1:(\d+)", line)
                if match:
                    url_holder.append(match.group(0))
                    ready.set()

    thread = threading.Thread(target=read_output, daemon=True)
    thread.start()
    return lines, ready, url_holder, thread


def expected_mapping(
    front_count: int,
    back_count: int,
    reverse_back: bool,
    front_file: Path | str,
    back_file: Path | str,
) -> list[dict[str, int | str]]:
    front_name = Path(front_file).name
    back_name = Path(back_file).name
    mapping: list[dict[str, int | str]] = []
    for front_page in range(1, front_count + 1):
        mapping.append(
            {
                "output_page": len(mapping) + 1,
                "side": "front",
                "source_page": front_page,
                "source_file": front_name,
            }
        )
        if front_page <= back_count:
            back_page = back_count - front_page + 1 if reverse_back else front_page
            mapping.append(
                {
                    "output_page": len(mapping) + 1,
                    "side": "back",
                    "source_page": back_page,
                    "source_file": back_name,
                }
            )
    return mapping


def post_info(
    page: Page,
    url: str,
    front_path: Path,
    back_path: Path,
    reverse_back: bool,
    http_log: list[dict[str, Any]],
) -> tuple[int, dict[str, Any]]:
    response = page.request.post(
        f"{url}/api/duplex/info",
        multipart={
            "front": {
                "name": front_path.name,
                "mimeType": "application/pdf",
                "buffer": front_path.read_bytes(),
            },
            "back": {
                "name": back_path.name,
                "mimeType": "application/pdf",
                "buffer": back_path.read_bytes(),
            },
            "reverse_back": "true" if reverse_back else "false",
        },
        timeout=30000,
    )
    body = response.text()
    try:
        payload = response.json()
    except Exception:
        payload = {"body": body}
    http_log.append(
        {
            "method": "POST",
            "url": response.url,
            "status": response.status,
            "response": payload,
        }
    )
    return response.status, payload


def post_download(
    page: Page,
    url: str,
    front_path: Path,
    back_path: Path,
    reverse_back: bool,
    output_path: Path,
    http_log: list[dict[str, Any]],
) -> None:
    response = page.request.post(
        f"{url}/api/duplex/download",
        multipart={
            "front": {
                "name": front_path.name,
                "mimeType": "application/pdf",
                "buffer": front_path.read_bytes(),
            },
            "back": {
                "name": back_path.name,
                "mimeType": "application/pdf",
                "buffer": back_path.read_bytes(),
            },
            "reverse_back": "true" if reverse_back else "false",
        },
        timeout=30000,
    )
    body = response.body()
    http_log.append(
        {
            "method": "POST",
            "url": response.url,
            "status": response.status,
            "content_type": response.headers.get("content-type"),
            "response_bytes": len(body),
        }
    )
    assert response.status == 200, body[:1000]
    output_path.write_bytes(body)


def assert_info_mapping(
    page: Page,
    url: str,
    front_path: Path,
    back_path: Path,
    reverse_back: bool,
    http_log: list[dict[str, Any]],
) -> dict[str, Any]:
    status, payload = post_info(
        page, url, front_path, back_path, reverse_back, http_log
    )
    assert status == 200, payload
    front_count = len(PdfReader(front_path).pages)
    back_count = len(PdfReader(back_path).pages)
    expected = expected_mapping(
        front_count,
        back_count,
        reverse_back,
        front_file=front_path,
        back_file=back_path,
    )
    assert payload.get("mapping") == expected, payload
    assert payload.get("front_pages") == front_count, payload
    assert payload.get("back_pages") == back_count, payload
    assert payload.get("output_pages") == len(expected), payload
    assert payload.get("reverse_back") is reverse_back, payload
    return payload


def assert_pdf_page_sequence(
    path: Path, expected: list[tuple[str, int]]
) -> dict[str, Any]:
    reader = PdfReader(path)
    assert len(reader.pages) == len(expected), (len(reader.pages), expected)
    parsed_pages: list[dict[str, Any]] = []
    actual_markers: list[tuple[str, int]] = []
    for page_number, pdf_page in enumerate(reader.pages, start=1):
        text = pdf_page.extract_text() or ""
        matches = MARKER_PATTERN.findall(text)
        assert len(matches) == 1, (page_number, text, matches)
        side, marker_text = matches[0]
        marker = int(marker_text)
        actual_markers.append((side, marker))
        spec = page_spec(side, marker)
        actual_width = round(float(pdf_page.mediabox.width), 2)
        actual_height = round(float(pdf_page.mediabox.height), 2)
        actual_rotation = int(pdf_page.rotation or 0)
        assert actual_width == spec["width"], (page_number, actual_width, spec)
        assert actual_height == spec["height"], (page_number, actual_height, spec)
        assert actual_rotation == spec["rotation"], (page_number, actual_rotation, spec)
        parsed_pages.append(
            {
                "output_page": page_number,
                "marker": f"{side}-{marker}",
                "text": text.strip(),
                "width": actual_width,
                "height": actual_height,
                "rotation": actual_rotation,
            }
        )

    assert actual_markers == expected, (actual_markers, expected)
    return {"page_count": len(reader.pages), "pages": parsed_pages}


def assert_downloaded_pdf(
    path: Path,
    front_markers: tuple[int, ...],
    back_markers: tuple[int, ...],
    reverse_back: bool,
    front_file: Path | str,
    back_file: Path | str,
) -> dict[str, Any]:
    mapping = expected_mapping(
        len(front_markers),
        len(back_markers),
        reverse_back,
        front_file=front_file,
        back_file=back_file,
    )
    expected_markers: list[tuple[str, int]] = []
    for entry in mapping:
        source_page = int(entry["source_page"])
        markers = front_markers if entry["side"] == "front" else back_markers
        expected_markers.append((str(entry["side"]).upper(), markers[source_page - 1]))

    result = assert_pdf_page_sequence(path, expected_markers)
    pages = result["pages"]
    assert isinstance(pages, list) and len(pages) == len(mapping), (pages, mapping)
    for parsed_page, entry in zip(pages, mapping, strict=True):
        markers = front_markers if entry["side"] == "front" else back_markers
        expected_marker = (
            f"{str(entry['side']).upper()}-"
            f"{markers[int(entry['source_page']) - 1]}"
        )
        assert parsed_page.get("output_page") == entry["output_page"], (
            parsed_page,
            entry,
        )
        assert parsed_page.get("marker") == expected_marker, (parsed_page, entry)
        page_mapping = {
            "output_page": parsed_page["output_page"],
            "side": entry["side"],
            "source_page": entry["source_page"],
            "source_file": entry["source_file"],
        }
        assert page_mapping == entry, (page_mapping, entry)
        parsed_page.update(
            {
                "side": entry["side"],
                "source_page": entry["source_page"],
                "source_file": entry["source_file"],
            }
        )
    result["mapping"] = mapping
    return result


def assert_ui_mapping(
    page: Page, expected: list[dict[str, int | str]]
) -> dict[str, Any]:
    panel = duplex_panel(page)
    count_text = page.locator("#page-count").inner_text().strip()
    count_match = re.search(r"\d+", count_text)
    expected_count = len(expected)
    assert count_match and int(count_match.group()) == expected_count, (
        count_text,
        expected_count,
    )

    mapping_candidates = panel.locator(
        "[data-duplex-mapping], [data-page-mapping], "
        ".duplex-mapping, .duplex-page-map, .duplex-preview"
    ).all_inner_texts()
    mapping_text = max(mapping_candidates, key=len, default="")
    if not mapping_text.strip():
        mapping_text = panel.inner_text()

    actual: list[dict[str, int | str]] = []
    mapping_pattern = re.compile(
        r"^第\s*(\d+)\s*页：(.+?)\s*·\s*来源第\s*(\d+)\s*页\s*$"
    )
    for line in mapping_text.splitlines():
        match = mapping_pattern.match(line.strip())
        if not match:
            continue
        output_page = int(match.group(1))
        source_file = match.group(2).strip()
        source_page = int(match.group(3))
        if not 1 <= output_page <= len(expected):
            actual.append(
                {
                    "output_page": output_page,
                    "side": "",
                    "source_page": source_page,
                    "source_file": source_file,
                }
            )
            continue
        actual.append(
            {
                "output_page": output_page,
                "side": expected[output_page - 1]["side"],
                "source_page": source_page,
                "source_file": source_file,
            }
        )

    assert actual == expected, {
        "expected_mapping": expected,
        "visible_mapping": actual,
        "visible_text": mapping_text,
    }
    return {
        "page_count_text": count_text,
        "mapping": actual,
        "visible_text": mapping_text,
    }


def select_back_order(page: Page, reverse_back: bool) -> None:
    panel = duplex_panel(page)
    selects = panel.locator("select")
    for index in range(selects.count()):
        control = selects.nth(index)
        option_index = control.evaluate(
            """(element, reverseBack) => {
                const pattern = reverseBack
                    ? /倒序|逆序|反序|反向|reverse|^(1|true)$/i
                    : /同序|相同|正序|顺序相同|保持原顺序|same|forward|original order|^(0|false)$/i;
                return Array.from(element.options).findIndex((option) =>
                    pattern.test(`${option.value} ${option.textContent}`.trim())
                );
            }""",
            arg=reverse_back,
        )
        if option_index >= 0:
            value = control.evaluate(
                "(element, optionIndex) => element.options[optionIndex].value",
                arg=option_index,
            )
            control.select_option(value)
            return

    controls = panel.locator(
        "input, select, button, [role='radio'], [role='switch'], [aria-pressed]"
    )
    descriptors = controls.evaluate_all(
        "elements => elements.map(element => ({"
        "tag: element.tagName.toLowerCase(), type: element.type || '', "
        "name: element.name || '', value: element.value || '', id: element.id || '', "
        "role: element.getAttribute('role') || '', "
        "checked: Boolean(element.checked), "
        "ariaChecked: element.getAttribute('aria-checked') || '', "
        "ariaPressed: element.getAttribute('aria-pressed') || '', "
        "text: [element.innerText, element.getAttribute('aria-label'), "
        "Array.from(element.labels || []).map(label => label.innerText).join(' '), "
        "element.closest('label')?.innerText].filter(Boolean).join(' ')"
        "}))"
    )
    reverse_words = ("倒序", "逆序", "反序", "反向", "reverse")
    same_words = ("同序", "相同", "正序", "顺序相同", "保持原顺序", "same", "forward")
    for index, descriptor in enumerate(descriptors):
        metadata = " ".join(
            str(descriptor.get(key, ""))
            for key in ("name", "value", "id", "text")
        ).lower()
        recognized = any(word.lower() in metadata for word in reverse_words + same_words)
        if not recognized:
            continue
        is_reverse_option = any(word.lower() in metadata for word in reverse_words)
        is_same_option = any(word.lower() in metadata for word in same_words)
        if descriptor["tag"] == "input" and descriptor["type"] == "radio":
            if (reverse_back and is_reverse_option) or (not reverse_back and is_same_option):
                controls.nth(index).check()
                return
        elif descriptor["tag"] == "input" and descriptor["type"] == "checkbox":
            if any(word.lower() in metadata for word in reverse_words):
                controls.nth(index).set_checked(reverse_back)
                return
        elif descriptor.get("role") == "switch":
            if any(word.lower() in metadata for word in reverse_words):
                is_checked = (
                    descriptor.get("ariaChecked") == "true"
                    or descriptor.get("ariaPressed") == "true"
                    or descriptor.get("checked") is True
                )
                if is_checked != reverse_back:
                    controls.nth(index).click()
                return
        elif descriptor["tag"] == "button" or descriptor.get("role") == "radio":
            if (reverse_back and is_reverse_option) or (not reverse_back and is_same_option):
                pressed = descriptor.get("ariaPressed")
                if pressed not in {"true", "false"} or (pressed == "true") != reverse_back:
                    controls.nth(index).click()
                return
    raise AssertionError(f"Could not locate duplex back-order control: {descriptors}")


def duplex_tab(page: Page):
    tabs = page.locator('[data-tool="duplex"]')
    assert tabs.count() == 1, f"Expected one duplex tab, found {tabs.count()}"
    return tabs


def duplex_panel(page: Page):
    panel = page.locator('[data-tool-panel="duplex"]')
    assert panel.count() == 1, f"Expected one duplex panel, found {panel.count()}"
    return panel


def activate_duplex_panel(page: Page):
    tab = duplex_tab(page)
    tab.wait_for(state="visible", timeout=30000)
    tab.click()
    panel = duplex_panel(page)
    panel.wait_for(state="visible", timeout=30000)
    return panel


def duplex_file_inputs(page: Page):
    panel = duplex_panel(page)
    inputs = panel.locator('input[type="file"]')
    assert inputs.count() == 2, f"Expected two duplex PDF inputs, found {inputs.count()}"
    return inputs


def duplex_input_order(inputs) -> tuple[int, int]:
    descriptors = inputs.evaluate_all(
        "elements => elements.map(element => ({"
        "name: element.name || '', id: element.id || '', "
        "ariaLabel: element.getAttribute('aria-label') || '', "
        "labels: Array.from(element.labels || []).map(label => label.innerText).join(' ')"
        "}))"
    )
    descriptions = [
        " ".join(str(value) for value in descriptor.values()).lower()
        for descriptor in descriptors
    ]
    front_matches = [
        index
        for index, description in enumerate(descriptions)
        if re.search(r"正面|front", description)
    ]
    back_matches = [
        index
        for index, description in enumerate(descriptions)
        if re.search(r"背面|back", description)
    ]
    if len(front_matches) == len(back_matches) == 1 and front_matches[0] != back_matches[0]:
        return front_matches[0], back_matches[0]
    return 0, 1


def download_button(page: Page):
    panel = duplex_panel(page)
    buttons = panel.locator("button.download")
    if buttons.count():
        button = buttons.last
    else:
        button = panel.get_by_role("button", name=re.compile("下载|重组"))
    button.wait_for(state="visible", timeout=30000)
    return button


def wait_for_ui_mapping(
    page: Page,
    button,
    expected: list[dict[str, int | str]],
    timeout_seconds: float = 30,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_error: AssertionError | None = None
    while time.monotonic() < deadline:
        if button.is_enabled():
            try:
                return assert_ui_mapping(page, expected)
            except AssertionError as error:
                last_error = error
        page.wait_for_timeout(100)
    raise AssertionError(
        f"The duplex UI did not settle to the expected mapping: {last_error}"
    ) from last_error


def install_duplex_info_race(page: Page) -> None:
    page.add_init_script(
        """
        (() => {
          const originalFetch = window.fetch.bind(window);
          const race = {
            firstReleased: false,
            firstResponseReturned: false,
            firstStarted: false,
            infoRequests: 0,
            secondCompleted: false,
          };
          let releaseFirst;
          const firstRelease = new Promise((resolve) => {
            releaseFirst = resolve;
          });
          window.__pdfquayDuplexRace = {
            state: race,
            releaseFirst() {
              race.firstReleased = true;
              releaseFirst();
            },
          };
          window.fetch = async (...args) => {
            const input = args[0];
            const requestUrl = typeof input === "string" ? input : input?.url;
            let pathname;
            try {
              pathname = new URL(requestUrl, window.location.href).pathname;
            } catch {
              return originalFetch(...args);
            }
            if (pathname !== "/api/duplex/info") {
              return originalFetch(...args);
            }
            race.infoRequests += 1;
            if (race.infoRequests === 1) {
              race.firstStarted = true;
              await firstRelease;
              race.firstResponseReturned = true;
              return new Response(
                JSON.stringify({ valid: false, error: "旧请求故意失败" }),
                {
                  status: 503,
                  headers: { "Content-Type": "application/json" },
                },
              );
            }
            const response = await originalFetch(...args);
            if (race.infoRequests === 2) {
              race.secondCompleted = true;
            }
            return response;
          };
        })();
        """
    )


def wait_for_duplex_info_race_state(
    page: Page, key: str, timeout_seconds: float = 30
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_state: dict[str, Any] = {}
    while time.monotonic() < deadline:
        state = page.evaluate(
            """(stateKey) => {
                const race = window.__pdfquayDuplexRace;
                return race ? { ...race.state } : {};
            }""",
            key,
        )
        if isinstance(state, dict):
            last_state = state
            if state.get(key):
                return state
        page.wait_for_timeout(100)
    raise AssertionError(f"Duplex info race did not reach {key}: {last_state}")


def run_ui_stale_info_error_regression(
    page: Page,
    front_path: Path,
    back_path: Path,
) -> dict[str, Any]:
    activate_duplex_panel(page)
    set_duplex_files(page, front_path, back_path)
    first_state = wait_for_duplex_info_race_state(page, "firstStarted")
    select_back_order(page, True)
    second_state = wait_for_duplex_info_race_state(page, "secondCompleted")
    button = download_button(page)
    expected = expected_mapping(
        len(PdfReader(front_path).pages),
        len(PdfReader(back_path).pages),
        True,
        front_file=front_path,
        back_file=back_path,
    )
    visible_before_release = wait_for_ui_mapping(page, button, expected)
    error_before_release = page.locator("#duplex-error").inner_text().strip()
    assert not error_before_release, error_before_release
    assert button.is_enabled(), "The latest duplex info response did not enable download"

    page.evaluate("() => window.__pdfquayDuplexRace.releaseFirst()")
    released_state = wait_for_duplex_info_race_state(page, "firstResponseReturned")
    deadline = time.monotonic() + 30
    visible_after_release: dict[str, Any] | None = None
    error_after_release = ""
    while time.monotonic() < deadline:
        error_after_release = page.locator("#duplex-error").inner_text().strip()
        if not error_after_release and button.is_enabled():
            try:
                visible_after_release = assert_ui_mapping(page, expected)
                break
            except AssertionError:
                pass
        page.wait_for_timeout(100)
    assert visible_after_release is not None, {
        "state": released_state,
        "error": error_after_release,
    }
    assert not error_after_release, error_after_release
    assert button.is_enabled(), "The stale 503 disabled the current duplex download"
    final_state = page.evaluate(
        "() => ({ ...window.__pdfquayDuplexRace.state })"
    )
    assert final_state.get("infoRequests") == 2, final_state
    return {
        "first_request": first_state,
        "second_request": second_state,
        "visible_mapping_before_release": visible_before_release,
        "download_enabled_before_release": True,
        "first_request_released": released_state.get("firstReleased", False),
        "first_response_returned": released_state.get("firstResponseReturned", False),
        "visible_mapping_after_release": visible_after_release,
        "error_text_after_release": error_after_release,
        "download_enabled_after_release": button.is_enabled(),
        "final_state": final_state,
    }


def set_duplex_files(page: Page, front_path: Path, back_path: Path) -> None:
    inputs = duplex_file_inputs(page)
    front_index, back_index = duplex_input_order(inputs)
    inputs.nth(front_index).set_input_files(front_path)
    inputs.nth(back_index).set_input_files(back_path)


def run_ui_download(
    page: Page,
    front_path: Path,
    back_path: Path,
    reverse_back: bool,
    download_path: Path,
    screenshot_path: Path,
) -> dict[str, Any]:
    activate_duplex_panel(page)
    set_duplex_files(page, front_path, back_path)
    select_back_order(page, reverse_back)
    button = download_button(page)
    front_count = len(PdfReader(front_path).pages)
    back_count = len(PdfReader(back_path).pages)
    expected = expected_mapping(
        front_count,
        back_count,
        reverse_back,
        front_file=front_path,
        back_file=back_path,
    )
    visible_mapping = wait_for_ui_mapping(
        page,
        button,
        expected,
    )
    page.screenshot(path=screenshot_path, full_page=True)
    with page.expect_download(timeout=30000) as download_event:
        button.click()
    download_event.value.save_as(download_path)
    return {"screenshot": str(screenshot_path), **visible_mapping}


def run_ui_invalid_count(
    page: Page,
    front_path: Path,
    back_path: Path,
    screenshot_path: Path,
    upload_order: tuple[str, str] = ("front", "back"),
) -> dict[str, Any]:
    activate_duplex_panel(page)
    inputs = duplex_file_inputs(page)
    front_index, back_index = duplex_input_order(inputs)
    input_indexes = {"front": front_index, "back": back_index}
    input_paths = {"front": front_path, "back": back_path}
    for side in upload_order:
        inputs.nth(input_indexes[side]).set_input_files(input_paths[side])
    hint = page.get_by_text(INVALID_COUNT_ERROR, exact=True)
    hint.wait_for(state="visible", timeout=30000)
    assert hint.is_visible(), f"The invalid-count hint is not visible: {INVALID_COUNT_ERROR}"
    selected_files = {
        side: inputs.nth(input_indexes[side]).evaluate(
            "(input) => Array.from(input.files, (file) => ({name: file.name, size: file.size}))"
        )
        for side in ("front", "back")
    }
    expected_files = {
        side: [{"name": input_paths[side].name, "size": input_paths[side].stat().st_size}]
        for side in ("front", "back")
    }
    assert selected_files == expected_files, (selected_files, expected_files)
    page.screenshot(path=screenshot_path, full_page=True)
    button = download_button(page)
    is_download_enabled = button.is_enabled()
    assert not is_download_enabled, "Invalid page counts enabled the download button"

    download_events: list[str] = []
    download_requests: list[str] = []

    def record_download(download) -> None:
        download_events.append(download.suggested_filename)

    def record_request(request) -> None:
        if request.method == "POST" and request.url.rstrip("/").endswith(
            "/api/duplex/download"
        ):
            download_requests.append(request.url)

    page.on("download", record_download)
    page.on("request", record_request)
    click_error: str | None = None
    try:
        # Force a real browser click attempt even though the control is disabled.
        # The listeners below prove that this state cannot start either a browser
        # download or the download endpoint request.
        try:
            button.click(force=True, timeout=1000)
        except Exception as error:
            click_error = f"{type(error).__name__}: {error}"
        page.wait_for_timeout(500)
    finally:
        page.remove_listener("download", record_download)
        page.remove_listener("request", record_request)

    assert not download_events, download_events
    assert not download_requests, download_requests
    return {
        "error": INVALID_COUNT_ERROR,
        "hint_visible": hint.is_visible(),
        "selected_files": selected_files,
        "files_retained": selected_files == expected_files,
        "download_enabled": is_download_enabled,
        "download_event_count": len(download_events),
        "download_request_count": len(download_requests),
        "download_request_urls": download_requests,
        "click_error": click_error,
        "screenshot": str(screenshot_path),
    }


def write_evidence(
    evidence: Path,
    browser_lines: list[str],
    server_lines: list[str],
    http_log: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    (evidence / "browser.log").write_text(
        "\n".join(browser_lines) + ("\n" if browser_lines else ""),
        encoding="utf-8",
    )
    (evidence / "server.log").write_text("".join(server_lines), encoding="utf-8")
    (evidence / "http-log.json").write_text(
        json.dumps(http_log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (evidence / "parsed-results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def main() -> Path:
    evidence = evidence_directory()
    sources = {
        "front": evidence / "front-odd-3-pages.pdf",
        "front_one": evidence / "front-one-page.pdf",
        "back_one": evidence / "back-one-page.pdf",
        "front_two": evidence / "front-two-pages.pdf",
        "back_two": evidence / "back-two-pages.pdf",
        "back_same": evidence / "back-same-order-3-pages.pdf",
        "back_reverse": evidence / "back-reversed-3-pages.pdf",
        "back_short_reverse": evidence / "back-reversed-2-pages.pdf",
        "back_invalid": evidence / "back-invalid-1-page.pdf",
    }
    create_pdf(sources["front"], "FRONT", (1, 3, 5))
    create_pdf(sources["front_one"], "FRONT", (1,))
    create_pdf(sources["back_one"], "BACK", (2,))
    create_pdf(sources["front_two"], "FRONT", (1, 3))
    create_pdf(sources["back_two"], "BACK", (2, 4))
    create_pdf(sources["back_same"], "BACK", (2, 4, 6))
    create_pdf(sources["back_reverse"], "BACK", (6, 4, 2))
    create_pdf(sources["back_short_reverse"], "BACK", (4, 2))
    create_pdf(sources["back_invalid"], "BACK", (2,))
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sources.values()
    }

    browser_lines: list[str] = []
    server_lines: list[str] = []
    http_log: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "evidence_directory": str(evidence),
        "sources": {path.name: str(path) for path in sources.values()},
        "source_hashes_before": source_hashes,
        "source_validation": {},
        "api_info_cases": {},
        "downloads": {},
        "checks": {},
    }
    one_page_validation = assert_pdf_page_sequence(
        sources["front_one"], [("FRONT", 1)]
    )
    summary["source_validation"]["one_page_source"] = {
        "path": str(sources["front_one"]),
        **one_page_validation,
        "note": "A one-page output is not valid for duplex reassembly; output coverage starts at 2 pages.",
    }
    summary["checks"]["one_page_source"] = one_page_validation["page_count"] == 1
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-duplex-server-", dir=environment.get("TMPDIR")
    ) as temporary:
        server_temporary = Path(temporary) / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        server_ready: threading.Event | None = None
        server_url: list[str] = []
        server_reader: threading.Thread | None = None
        try:
            server_lines, server_ready, server_url, server_reader = start_server_log_reader(
                process
            )
            url = read_server_url(process, server_lines, server_ready, server_url)
            browser_errors: list[str] = []
            browser_responses: list[tuple[int, str]] = []

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(**browser_launch_options(playwright))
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
                page.on(
                    "pageerror",
                    lambda error: browser_errors.append(f"pageerror: {error}"),
                )
                page.on(
                    "request",
                    lambda request: browser_lines.append(
                        f"REQUEST {request.method} {request.url}"
                    ),
                )
                page.on(
                    "response",
                    lambda response: (
                        browser_lines.append(
                            f"RESPONSE {response.status} {response.url}"
                        ),
                        browser_responses.append((response.status, response.url)),
                        browser_errors.append(
                            f"HTTP {response.status}: {response.url}"
                        )
                        if response.status >= 500
                        else None,
                    ),
                )
                try:
                    install_duplex_info_race(page)
                    page.goto(url, wait_until="networkidle", timeout=30000)
                    ui_tab = page.locator(".tool-tab[data-tool='duplex']")
                    assert ui_tab.count() == 1, "The duplex scan-reassembly tab is missing"

                    for case_name, front_key, back_key, front_markers, back_markers in (
                        ("two_pages", "front_one", "back_one", (1,), (2,)),
                        ("three_pages", "front_two", "back_one", (1, 3), (2,)),
                        ("four_pages", "front_two", "back_two", (1, 3), (2, 4)),
                    ):
                        output_path = evidence / f"download-api-{case_name}.pdf"
                        post_download(
                            page,
                            url,
                            sources[front_key],
                            sources[back_key],
                            False,
                            output_path,
                            http_log,
                        )
                        parsed_result = assert_downloaded_pdf(
                            output_path,
                            front_markers,
                            back_markers,
                            False,
                            front_file=sources[front_key],
                            back_file=sources[back_key],
                        )
                        summary["downloads"][case_name] = {
                            "path": str(output_path),
                            **parsed_result,
                        }

                    same_info = assert_info_mapping(
                        page,
                        url,
                        sources["front"],
                        sources["back_same"],
                        False,
                        http_log,
                    )
                    summary["api_info_cases"]["same_order_equal_counts"] = same_info
                    reverse_info = assert_info_mapping(
                        page,
                        url,
                        sources["front"],
                        sources["back_reverse"],
                        True,
                        http_log,
                    )
                    summary["api_info_cases"]["reverse_order_equal_counts"] = reverse_info
                    extra_info = assert_info_mapping(
                        page,
                        url,
                        sources["front"],
                        sources["back_short_reverse"],
                        True,
                        http_log,
                    )
                    summary["api_info_cases"]["one_extra_front"] = extra_info
                    summary["checks"]["one_extra_front_mapping"] = extra_info["mapping"] == expected_mapping(
                        3,
                        2,
                        True,
                        front_file=sources["front"],
                        back_file=sources["back_short_reverse"],
                    )

                    status, invalid_payload = post_info(
                        page,
                        url,
                        sources["front"],
                        sources["back_invalid"],
                        False,
                        http_log,
                    )
                    assert status == 200, (status, invalid_payload)
                    assert invalid_payload.get("valid") is False, invalid_payload
                    assert invalid_payload.get("error") == INVALID_COUNT_ERROR, invalid_payload
                    summary["api_info_cases"]["invalid_count"] = {
                        "status": status,
                        "valid": invalid_payload["valid"],
                        "error": invalid_payload["error"],
                    }

                    stale_info_error = run_ui_stale_info_error_regression(
                        page,
                        sources["front"],
                        sources["back_reverse"],
                    )
                    summary["duplex_info_stale_error"] = stale_info_error
                    summary["checks"]["duplex_info_stale_error"] = (
                        stale_info_error["first_request"].get("firstStarted") is True
                        and stale_info_error["second_request"].get("secondCompleted") is True
                        and stale_info_error["first_request_released"] is True
                        and stale_info_error["first_response_returned"] is True
                        and not stale_info_error["error_text_after_release"]
                        and stale_info_error["download_enabled_before_release"] is True
                        and stale_info_error["download_enabled_after_release"] is True
                    )

                    same_download = evidence / "download-same-order.pdf"
                    same_screenshot = evidence / "same-order-before-download.png"
                    same_ui = run_ui_download(
                        page,
                        sources["front"],
                        sources["back_same"],
                        False,
                        same_download,
                        same_screenshot,
                    )
                    same_result = assert_downloaded_pdf(
                        same_download,
                        (1, 3, 5),
                        (2, 4, 6),
                        False,
                        front_file=sources["front"],
                        back_file=sources["back_same"],
                    )
                    summary["downloads"]["same_order"] = {
                        "path": str(same_download),
                        "ui": same_ui,
                        **same_result,
                    }

                    reverse_download = evidence / "download-reverse-order.pdf"
                    reverse_screenshot = evidence / "reverse-order-before-download.png"
                    reverse_ui = run_ui_download(
                        page,
                        sources["front"],
                        sources["back_reverse"],
                        True,
                        reverse_download,
                        reverse_screenshot,
                    )
                    reverse_result = assert_downloaded_pdf(
                        reverse_download,
                        (1, 3, 5),
                        (6, 4, 2),
                        True,
                        front_file=sources["front"],
                        back_file=sources["back_reverse"],
                    )
                    summary["downloads"]["reverse_order"] = {
                        "path": str(reverse_download),
                        "ui": reverse_ui,
                        **reverse_result,
                    }

                    reverse_extra_download = evidence / "download-reverse-one-extra-front.pdf"
                    reverse_extra_screenshot = evidence / "reverse-one-extra-before-download.png"
                    reverse_extra_ui = run_ui_download(
                        page,
                        sources["front"],
                        sources["back_short_reverse"],
                        True,
                        reverse_extra_download,
                        reverse_extra_screenshot,
                    )
                    reverse_extra_result = assert_downloaded_pdf(
                        reverse_extra_download,
                        (1, 3, 5),
                        (4, 2),
                        True,
                        front_file=sources["front"],
                        back_file=sources["back_short_reverse"],
                    )
                    summary["downloads"]["reverse_with_one_extra_front"] = {
                        "path": str(reverse_extra_download),
                        "ui": reverse_extra_ui,
                        **reverse_extra_result,
                    }
                    summary["checks"]["same_order"] = same_result["page_count"] == 6
                    summary["checks"]["same_order_output_pages"] = [
                        item["output_page"] for item in same_result["pages"]
                    ] == list(range(1, 7))
                    summary["checks"]["reverse_order"] = (
                        reverse_result["page_count"] == 6
                        and [item["marker"] for item in reverse_result["pages"]]
                        == ["FRONT-1", "BACK-2", "FRONT-3", "BACK-4", "FRONT-5", "BACK-6"]
                    )
                    summary["checks"]["reverse_order_output_pages"] = [
                        item["output_page"] for item in reverse_result["pages"]
                    ] == list(range(1, 7))
                    summary["checks"]["reverse_back_order"] = summary["checks"][
                        "reverse_order"
                    ]
                    summary["checks"]["one_extra_front_output"] = (
                        reverse_extra_result["page_count"] == 5
                        and reverse_extra_result["pages"][-1]["marker"] == "FRONT-5"
                    )
                    invalid_count_ui = run_ui_invalid_count(
                        page,
                        sources["front"],
                        sources["back_invalid"],
                        evidence / "invalid-count-ui-hint.png",
                    )
                    summary["invalid_count_ui"] = invalid_count_ui
                    summary["checks"]["invalid_count_ui_hint"] = invalid_count_ui[
                        "hint_visible"
                    ]
                    summary["checks"]["invalid_count_ui_files_retained"] = invalid_count_ui[
                        "files_retained"
                    ]
                    summary["checks"]["invalid_count_ui_button_disabled"] = not invalid_count_ui[
                        "download_enabled"
                    ]
                    summary["checks"]["invalid_count_ui_no_download_event"] = (
                        invalid_count_ui["download_event_count"] == 0
                    )
                    summary["checks"]["invalid_count_ui_no_download_request"] = (
                        invalid_count_ui["download_request_count"] == 0
                    )
                    error_responses = [
                        response
                        for response in browser_responses
                        if response[0] >= 400
                    ]
                    assert not error_responses, error_responses
                    assert not browser_errors, "Browser errors or HTTP 5xx:\n" + "\n".join(
                        browser_errors
                    )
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
                    browser_lines.extend(browser_errors)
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
            summary["source_hashes_after"] = {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sources.values()
            }
            summary["checks"]["source_hashes_unchanged"] = (
                summary["source_hashes_before"] == summary["source_hashes_after"]
            )
            write_evidence(evidence, browser_lines, server_lines, http_log, summary)
        assert not any(server_temporary.iterdir()), "The service left temporary files"

    assert summary["checks"].get("source_hashes_unchanged"), summary
    assert summary["checks"].get("same_order"), summary
    assert summary["checks"].get("same_order_output_pages"), summary
    assert summary["checks"].get("reverse_back_order"), summary
    assert summary["checks"].get("reverse_order_output_pages"), summary
    assert summary["checks"].get("one_extra_front_output"), summary
    assert summary["checks"].get("duplex_info_stale_error"), summary
    assert summary["checks"].get("invalid_count_ui_hint"), summary
    assert summary["checks"].get("invalid_count_ui_files_retained"), summary
    assert summary["checks"].get("invalid_count_ui_button_disabled"), summary
    assert summary["checks"].get("invalid_count_ui_no_download_event"), summary
    assert summary["checks"].get("invalid_count_ui_no_download_request"), summary
    return evidence


def _read_evidence(evidence: Path, name: str) -> object:
    return json.loads((evidence / name).read_text(encoding="utf-8"))


def _print_download_result(name: str, result: dict[str, Any]) -> None:
    pages = result.get("pages", [])
    if not isinstance(pages, list):
        pages = []
    markers = "、".join(str(page.get("marker", "")) for page in pages)
    page_numbers = "、".join(str(page.get("output_page", "")) for page in pages)
    print(f"下载产物（{name}）：{result.get('path')}")
    print(f"  独立读取输出页码：{page_numbers}")
    print(f"  独立读取来源标记：{markers}")


def run_duplex_interleave_smoke() -> None:
    evidence = main()
    summary = _read_evidence(evidence, "parsed-results.json")
    http_log = _read_evidence(evidence, "http-log.json")
    if not isinstance(summary, dict) or not isinstance(http_log, list):
        raise AssertionError("冒烟证据格式无效")

    print(f"PDFQuay duplex reassembly browser smoke test passed: {evidence}")
    print(f"证据目录：{evidence}")
    print("实际 HTTP 请求：")
    for request in http_log:
        if not isinstance(request, dict):
            continue
        method = request.get("method", "")
        url = request.get("url", "")
        status = request.get("status", "")
        print(f"  {method} {url} -> HTTP {status}")

    downloads = summary.get("downloads", {})
    if not isinstance(downloads, dict):
        raise AssertionError("下载证据格式无效")
    for name in ("same_order", "reverse_order", "reverse_with_one_extra_front"):
        result = downloads.get(name)
        if isinstance(result, dict):
            _print_download_result(name, result)

    checks = summary.get("checks", {})
    if not isinstance(checks, dict):
        raise AssertionError("断言证据格式无效")
    print("关键断言：")
    for name, value in checks.items():
        print(f"  {name}: {'通过' if value else '失败'}")


def run() -> None:
    run_duplex_interleave_smoke()


if __name__ == "__main__":
    run()
