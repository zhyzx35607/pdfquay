"""Exercise PDF page extraction through the local HTTP application."""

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
PAGE_COUNT = 12
SELECTIONS = (
    ("2-4,7,10-12", [2, 3, 4, 7, 10, 11, 12]),
    ("7,2-4,2", [7, 2, 3, 4, 2]),
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def create_pdf(path: Path) -> None:
    """Create a real PDF with a distinct searchable marker on every page."""
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page()
            page.insert_text(
                (72, 72),
                f"PDFQUAY-EXTRACT-PAGE-{page_number}",
                fontsize=18,
            )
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
    raise AssertionError(
        "The local service did not report its URL "
        f"(exit code: {process.poll()}): {output}"
    )


def request_multipart(
    url: str,
    endpoint: str,
    filename: str,
    contents: bytes,
    fields: dict[str, str] | None = None,
) -> tuple[int, bytes, object]:
    """POST a PDF and form fields as a multipart request."""
    boundary = "pdfquay-page-extract-smoke-boundary"
    chunks = [
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
        b"Content-Type: application/pdf\r\n\r\n",
        contents,
        b"\r\n",
    ]
    for name, value in (fields or {}).items():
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
        f"{url}{endpoint}",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def error_detail(body: bytes) -> str:
    """Return a useful error message from a JSON or plain-text response."""
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return body.decode(errors="replace")
    if isinstance(payload, dict) and isinstance(payload.get("error"), str):
        return payload["error"]
    return str(payload)


def page_numbers(downloaded: bytes) -> list[int]:
    """Extract the marker page numbers from a downloaded PDF."""
    reader = PdfReader(io.BytesIO(downloaded))
    numbers: list[int] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-EXTRACT-PAGE-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        page_number = int(matches[0])
        assert 1 <= page_number <= PAGE_COUNT, (text, page_number)
        numbers.append(page_number)
    return numbers


def assert_preview(preview: bytes, source: bytes, source_page: int) -> None:
    """Verify the PNG renders the selected original page, without alterations."""
    assert preview.startswith(PNG_SIGNATURE)
    rendered = pymupdf.Pixmap(preview)
    with pymupdf.open(stream=source, filetype="pdf") as document:
        page = document[source_page - 1]
        scale = min(1200 / page.rect.width, 1200 / page.rect.height)
        expected = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    assert (rendered.width, rendered.height, rendered.n) == (
        expected.width,
        expected.height,
        expected.n,
    ), source_page
    assert rendered.samples == expected.samples, source_page


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-page-extract-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)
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

            for selection, expected in SELECTIONS:
                fields = {"ranges": selection}
                status, info_body, info_headers = request_multipart(
                    url, "/api/extract/info", source.name, source_bytes, fields
                )
                assert status == 200, (status, error_detail(info_body))
                assert info_headers.get_content_type() == "application/json"
                information = json.loads(info_body)
                assert information["pages"] == expected, information
                assert information["page_count"] == PAGE_COUNT, information

                for output_page, source_page in enumerate(expected, start=1):
                    status, preview_body, preview_headers = request_multipart(
                        url,
                        "/api/extract/preview",
                        source.name,
                        source_bytes,
                        {**fields, "page": str(output_page)},
                    )
                    assert status == 200, (status, error_detail(preview_body))
                    assert preview_headers.get_content_type() == "image/png"
                    assert_preview(preview_body, source_bytes, source_page)

                for endpoint in ("/api/extract/download", "/api/extract-pages"):
                    download_fields = (
                        {"pages": selection} if endpoint == "/api/extract-pages" else fields
                    )
                    status, downloaded, headers = request_multipart(
                        url, endpoint, source.name, source_bytes, download_fields
                    )
                    assert status == 200, (endpoint, status, error_detail(downloaded))
                    assert headers.get_content_type() == "application/pdf"
                    assert "attachment" in headers.get("Content-Disposition", "").lower()
                    assert page_numbers(downloaded) == expected, (endpoint, selection)

            for endpoint in (
                "/api/extract/info",
                "/api/extract/preview",
                "/api/extract/download",
                "/api/extract-pages",
            ):
                field = "pages" if endpoint == "/api/extract-pages" else "ranges"
                status, invalid_body, _headers = request_multipart(
                    url,
                    endpoint,
                    source.name,
                    source_bytes,
                    {field: "13", "page": "1"},
                )
                assert status == 400, (endpoint, status, error_detail(invalid_body))
                assert "页码 13 超出 PDF 的总页数 12。" in error_detail(invalid_body)

            assert hashlib.sha256(source.read_bytes()).digest() == source_hash
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            finally:
                if process.stdout is not None:
                    process.stdout.close()
        assert not any(server_temporary.iterdir()), "The service left temporary files"

    print("PDFQuay page-extract HTTP smoke test passed")


if __name__ == "__main__":
    main()
