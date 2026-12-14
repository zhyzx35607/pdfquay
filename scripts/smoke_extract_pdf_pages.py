"""Exercise PDF page extraction through the local HTTP application.

This is intentionally a small end-to-end check.  It starts the same service
used by the web application, uploads a real multi-page PDF, and reads the
downloaded result back as a PDF.
"""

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
import urllib.error
import urllib.request
from pathlib import Path

import pymupdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGES = ("PAGE-THREE", "PAGE-ONE", "PAGE-ONE", "PAGE-TWO")


def create_pdf(path: Path) -> None:
    """Create a PDF whose pages have distinct searchable markers."""
    with pymupdf.open() as document:
        for number in range(1, 5):
            page = document.new_page()
            page.insert_text((72, 72), f"PAGE-{['ONE', 'TWO', 'THREE', 'FOUR'][number - 1]}")
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read the development server URL printed by Flask."""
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
    raise AssertionError(f"The local service did not report its URL: {output}")


def request_multipart(
    url: str,
    filename: str,
    contents: bytes,
    fields: dict[str, str],
    expected_status: int = 200,
) -> tuple[bytes, object]:
    """POST a PDF and form fields as a multipart request."""
    boundary = "pdfquay-extract-pages-smoke-boundary"
    chunks = [
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
        b"Content-Type: application/pdf\r\n\r\n",
        contents,
        b"\r\n",
    ]
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())

    request = urllib.request.Request(
        f"{url}/api/extract-pages",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            assert response.status == expected_status, response.status
            return response.read(), response.headers
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        if error.code == expected_status:
            return detail.encode(), error.headers
        raise AssertionError(f"/api/extract-pages returned HTTP {error.code}: {detail}") from error


def assert_extracted_pdf(source: bytes, downloaded: bytes) -> None:
    """Check the count, requested order, and readability of the download."""
    with pymupdf.open(stream=downloaded, filetype="pdf") as document:
        assert document.page_count == len(PAGES), document.page_count
        text = [page.get_text() for page in document]
    assert all(marker in page_text for marker, page_text in zip(PAGES, text, strict=True)), text

    reader = PdfReader(io.BytesIO(downloaded))
    assert len(reader.pages) == len(PAGES), len(reader.pages)
    assert source != downloaded


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )

    with tempfile.TemporaryDirectory(prefix="pdfquay-extract-pages-") as temporary:
        root = Path(temporary)
        source = root / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).digest()

        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            with urllib.request.urlopen(f"{url}/", timeout=10) as response:
                assert response.status == 200

            downloaded, headers = request_multipart(
                url,
                source.name,
                source_bytes,
                {"pages": "3,1,1-2"},
            )
            assert headers.get_content_type() == "application/pdf", headers
            assert_extracted_pdf(source_bytes, downloaded)

            invalid_response, invalid_headers = request_multipart(
                url,
                source.name,
                source_bytes,
                {"pages": "1,,2"},
                expected_status=400,
            )
            assert invalid_headers.get_content_type() == "application/json", invalid_headers
            assert "无效的页码范围" in json.loads(invalid_response)["error"]
            assert hashlib.sha256(source.read_bytes()).digest() == source_hash
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout:
                process.stdout.close()

    print("PDFQuay extract-pages HTTP smoke test passed")


if __name__ == "__main__":
    main()
