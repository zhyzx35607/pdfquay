"""Verify selected-page rotation through the local HTTP application."""

from __future__ import annotations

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
from pathlib import Path

import pymupdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 5
RANGES = "2,4"
ANGLE = 90
EXPECTED_ROTATIONS = [0, 90, 0, 90, 0]
BOUNDARY = "pdfquay-page-rotation-smoke-boundary"


def create_pdf(path: Path) -> None:
    """Create a real portrait PDF with a unique marker on each page."""
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72),
                f"PDFQUAY-ROTATION-PAGE-{page_number}",
                fontsize=18,
            )
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    if process.stdout is None:
        raise AssertionError("The service has no captured output")

    deadline = time.monotonic() + 10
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


def rotate_request(
    url: str,
    filename: str,
    contents: bytes,
) -> tuple[int, bytes, object]:
    chunks = [
        f"--{BOUNDARY}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
        b"Content-Type: application/pdf\r\n\r\n",
        contents,
        b"\r\n",
    ]
    for name, value in (("ranges", RANGES), ("angle", str(ANGLE))):
        chunks.extend(
            [
                f"--{BOUNDARY}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    chunks.append(f"--{BOUNDARY}--\r\n".encode())

    request = urllib.request.Request(
        f"{url}/api/rotate/download",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def assert_rotated_pdf(downloaded: bytes) -> None:
    reader = PdfReader(io.BytesIO(downloaded))
    assert len(reader.pages) == PAGE_COUNT, len(reader.pages)

    markers = []
    rotations = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-ROTATION-PAGE-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append(int(matches[0]))
        rotations.append(page.rotation)

    assert markers == list(range(1, PAGE_COUNT + 1)), markers
    assert rotations == EXPECTED_ROTATIONS, rotations

    with pymupdf.open(stream=downloaded, filetype="pdf") as document:
        assert document.page_count == PAGE_COUNT
        orientations = [
            "landscape" if page.rect.width > page.rect.height else "portrait"
            for page in document
        ]
    assert orientations == ["portrait", "landscape", "portrait", "landscape", "portrait"], orientations


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-page-rotation-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)

        source = root / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()

        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            status, downloaded, headers = rotate_request(url, source.name, source_bytes)
            assert status == 200, (status, downloaded.decode(errors="replace"))
            assert headers.get_content_type() == "application/pdf"
            assert "attachment" in headers.get("Content-Disposition", "").lower()
            assert_rotated_pdf(downloaded)
            assert source.read_bytes() == source_bytes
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

    print("PDFQuay page-rotation HTTP smoke test passed")


if __name__ == "__main__":
    main()
