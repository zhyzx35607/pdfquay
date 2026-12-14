#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMP_ROOT="${TMPDIR:-/tmp/pdfquay}"
export TMPDIR="$TEMP_ROOT"
export PIP_CACHE_DIR="$TEMP_ROOT/pip-cache"
mkdir -p "$TEMP_ROOT"
RUN_DIR="$(mktemp -d "${TEMP_ROOT%/}/pdfquay-smoke-recovery.XXXXXX")"
ARTIFACT_DIR="$RUN_DIR/artifacts"
WORK_DIR="$RUN_DIR/work"
VENV_DIR="$WORK_DIR/venv"
APP_PID=""

mkdir -p "$ARTIFACT_DIR" "$WORK_DIR/tmp"
COMMAND_LOG="$ARTIFACT_DIR/commands.log"
APP_LOG="$ARTIFACT_DIR/application.log"
FIXTURE="$ARTIFACT_DIR/source-sanitized.pdf"
OUTPUT="$ARTIFACT_DIR/downloaded.pdf"

cleanup() {
  if [[ -n "$APP_PID" ]] && kill -0 "$APP_PID" 2>/dev/null; then
    kill "$APP_PID" 2>/dev/null || true
    wait "$APP_PID" 2>/dev/null || true
  fi
  if [[ -d "$VENV_DIR" ]]; then
    rm -rf "$VENV_DIR"
  fi
}
trap cleanup EXIT

run_logged() {
  local log_file="$1"
  shift
  printf '+' | tee -a "$COMMAND_LOG"
  printf ' %q' "$@" | tee -a "$COMMAND_LOG"
  printf '\n' | tee -a "$COMMAND_LOG"
  set +e
  "$@" 2>&1 | tee "$log_file"
  local status="${PIPESTATUS[0]}"
  set -e
  printf 'exit_code=%s\n' "$status" | tee -a "$COMMAND_LOG"
  return "$status"
}

printf '产物目录：%s\n' "$ARTIFACT_DIR"
run_logged "$ARTIFACT_DIR/venv.log" python3 -m venv "$VENV_DIR"
run_logged "$ARTIFACT_DIR/install.log" \
  "$VENV_DIR/bin/python" -m pip install "${ROOT}[smoke]"

cat > "$WORK_DIR/create_fixture.py" <<'PY'
from pathlib import Path
import sys

import pymupdf

output = Path(sys.argv[1])
with pymupdf.open() as document:
    for index in range(1, 3):
        page = document.new_page(width=612, height=792)
        page.insert_text((72, 100), f"PDFQUAY-SMOKE-PAGE-{index}", fontsize=18)
    document.save(output)
print(f"已生成两页脱敏样例：{output}")
PY
run_logged "$ARTIFACT_DIR/fixture.log" \
  "$VENV_DIR/bin/python" "$WORK_DIR/create_fixture.py" "$FIXTURE"

printf '+ cd %q && TMPDIR=%q PYTHONUNBUFFERED=1 %q -m pdfquay serve --host 127.0.0.1 --port 0\n' \
  "$ROOT" "$WORK_DIR/tmp" "$VENV_DIR/bin/python" | tee -a "$COMMAND_LOG"
(
  cd "$ROOT"
  export TMPDIR="$WORK_DIR/tmp" PYTHONUNBUFFERED=1
  exec "$VENV_DIR/bin/python" -m pdfquay serve --host 127.0.0.1 --port 0
) >"$APP_LOG" 2>&1 &
APP_PID="$!"

APP_URL=""
for attempt in $(seq 1 100); do
  if ! kill -0 "$APP_PID" 2>/dev/null; then
    cat "$APP_LOG"
    printf 'Web service exited before becoming ready.\n' >&2
    exit 1
  fi
  APP_URL="$(sed -nE 's/.*(http:\/\/127\.0\.0\.1:[0-9]+).*/\1/p' "$APP_LOG" | sed -n '1p')"
  if [[ -n "$APP_URL" ]]; then
    break
  fi
  sleep 0.2
done
if [[ -z "$APP_URL" ]]; then
  cat "$APP_LOG"
  printf 'Web service did not report its ephemeral port.\n' >&2
  exit 1
fi
printf 'Web service URL: %s\n' "$APP_URL" | tee -a "$COMMAND_LOG"

cat > "$WORK_DIR/browser_smoke.py" <<'PY'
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
PY

printf '+ TMPDIR=%q %q %q %q %q %q %q\n' \
  "$TEMP_ROOT" "$VENV_DIR/bin/python" "$WORK_DIR/browser_smoke.py" \
  "$APP_URL" "$FIXTURE" "$OUTPUT" "$ARTIFACT_DIR" | tee -a "$COMMAND_LOG"
run_logged "$ARTIFACT_DIR/browser.log" \
  env TMPDIR="$TEMP_ROOT" "$VENV_DIR/bin/python" \
  "$WORK_DIR/browser_smoke.py" "$APP_URL" "$FIXTURE" "$OUTPUT" "$ARTIFACT_DIR"

printf 'application log: %s\n' "$APP_LOG"
printf 'browser log: %s\n' "$ARTIFACT_DIR/browser.log"
printf 'downloaded PDF: %s\n' "$OUTPUT"
printf 'screenshots: %s, %s\n' \
  "$ARTIFACT_DIR/page-before-download.png" "$ARTIFACT_DIR/page-after-download.png"
printf 'command log: %s\n' "$COMMAND_LOG"
printf 'smoke_exit_code=0\n' | tee -a "$COMMAND_LOG"
