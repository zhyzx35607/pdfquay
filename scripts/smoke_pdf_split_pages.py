"""Verify selected-page PDF downloads over a real local HTTP server."""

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
PAGE_COUNT = 5
SELECTION = "4,2-3,2"
EXPECTED_PAGES = [4, 2, 3, 2]
BOUNDARY = "pdfquay-pdf-page-extract-smoke-boundary"


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page()
            page.insert_text((72, 72), f"PDFQUAY-SMOKE-PAGE-{page_number}", fontsize=18)
        document.save(path)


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


def post_multipart(
    url: str,
    endpoint: str,
    filename: str,
    pdf_bytes: bytes,
    fields: dict[str, str],
) -> tuple[int, bytes, object]:
    chunks = [
        f"--{BOUNDARY}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
        b"Content-Type: application/pdf\r\n\r\n",
        pdf_bytes,
        b"\r\n",
    ]
    for name, value in fields.items():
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
        f"{url}{endpoint}",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def assert_downloaded_pages(downloaded: bytes, expected: list[int]) -> None:
    reader = PdfReader(io.BytesIO(downloaded))
    assert len(reader.pages) == len(expected), len(reader.pages)
    actual = [
        re.findall(r"PDFQUAY-SMOKE-PAGE-(\d+)\b", page.extract_text() or "")
        for page in reader.pages
    ]
    assert actual == [[str(page_number)] for page_number in expected], actual


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(prefix="pdfquay-page-extract-http-") as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)
        source = root / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).digest()

        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "pdfquay",
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
            ],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)

            status, body, headers = post_multipart(
                url, "/api/extract/info", source.name, source_bytes, {"ranges": SELECTION}
            )
            assert status == 200, (status, body.decode(errors="replace"))
            assert headers.get_content_type() == "application/json"
            info = json.loads(body)
            assert info == {"page_count": PAGE_COUNT, "pages": EXPECTED_PAGES}, info

            for endpoint, field in (
                ("/api/extract/download", "ranges"),
                ("/api/extract-pages", "pages"),
            ):
                status, downloaded, headers = post_multipart(
                    url, endpoint, source.name, source_bytes, {field: SELECTION}
                )
                assert status == 200, (endpoint, status, downloaded.decode(errors="replace"))
                assert headers.get_content_type() == "application/pdf"
                assert "attachment" in headers.get("Content-Disposition", "").lower()
                assert_downloaded_pages(downloaded, EXPECTED_PAGES)

            status, error_body, headers = post_multipart(
                url,
                "/api/extract/download",
                source.name,
                source_bytes,
                {"ranges": str(PAGE_COUNT + 1)},
            )
            assert status == 400, (status, error_body.decode(errors="replace"))
            error = json.loads(error_body).get("error", "")
            assert "页码 6 超出 PDF 的总页数 5。" in error, error
            assert headers.get_content_type() == "application/json"
            assert hashlib.sha256(source.read_bytes()).digest() == source_hash
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout is not None:
                process.stdout.close()

        assert not any(server_temporary.iterdir()), "The service left temporary files"

    print("PDFQuay page-range PDF download HTTP smoke test passed")


if __name__ == "__main__":
    main()
