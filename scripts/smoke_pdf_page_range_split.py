"""Exercise page-range splitting through the real local HTTP service."""

from __future__ import annotations

import hashlib
import io
import os
import re
import select
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
RANGES = "1-2,4-5,6"
EXPECTED_PAGES = {
    "split-01.pdf": ("SMOKE PAGE 1", "SMOKE PAGE 2"),
    "split-02.pdf": ("SMOKE PAGE 4", "SMOKE PAGE 5"),
    "split-03.pdf": ("SMOKE PAGE 6",),
}


def create_pdf(path: Path) -> None:
    """Create a real PDF whose pages have distinct searchable markers."""
    with pymupdf.open() as document:
        for page_number in range(1, 7):
            page = document.new_page(width=595, height=842)
            page.insert_text((72, 100), f"SMOKE PAGE {page_number}", fontsize=18)
        document.save(path)


def wait_for_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read Flask's startup line without blocking forever."""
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
    raise AssertionError(f"The local service did not report its URL: {output}")


def upload_and_split(url: str, filename: str, contents: bytes) -> tuple[bytes, object]:
    boundary = "pdfquay-page-range-split-smoke-boundary"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + contents + (
        f"\r\n--{boundary}\r\n"
        'Content-Disposition: form-data; name="ranges"\r\n\r\n'
        f"{RANGES}\r\n"
        f"--{boundary}--\r\n"
    ).encode()
    request = urllib.request.Request(
        f"{url}/api/split",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read(), response.headers
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise AssertionError(f"/api/split returned HTTP {error.code}: {detail}") from error


def assert_split_archive(archive_bytes: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        assert archive.namelist() == list(EXPECTED_PAGES), archive.namelist()
        for name, expected_markers in EXPECTED_PAGES.items():
            data = archive.read(name)
            with pymupdf.open(stream=data, filetype="pdf") as document:
                assert document.page_count == len(expected_markers), (
                    name,
                    document.page_count,
                )
                for page, marker in zip(document, expected_markers, strict=True):
                    assert marker in page.get_text(), (name, marker)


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


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pdfquay-page-range-split-") as temporary:
        root = Path(temporary)
        source = root / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).digest()

        environment = os.environ.copy()
        environment["PYTHONUNBUFFERED"] = "1"
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = wait_for_server_url(process)
            archive_bytes, headers = upload_and_split(url, source.name, source_bytes)
            assert headers.get_content_type() == "application/zip"
            content_disposition = headers.get("Content-Disposition", "").lower()
            assert "attachment" in content_disposition
            assert ".zip" in content_disposition
            assert_split_archive(archive_bytes)
            assert hashlib.sha256(source.read_bytes()).digest() == source_hash
        finally:
            stop_server(process)

    print("PDFQuay page-range split HTTP smoke test passed")


if __name__ == "__main__":
    main()
