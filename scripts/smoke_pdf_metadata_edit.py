"""Verify PDF metadata editing through the local HTTP application."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pymupdf
from werkzeug.serving import make_server

from pdfquay.web import create_app


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        document.new_page(width=300, height=400).insert_text((36, 48), "Metadata smoke")
        document.set_metadata(
            {
                "title": "Original title",
                "author": "Original author",
                "subject": "Keep this subject",
            }
        )
        document.save(path)


def post_multipart(
    url: str,
    route: str,
    *,
    fields: dict[str, str] | None = None,
    filename: str | None = None,
    contents: bytes | None = None,
) -> tuple[int, bytes, object]:
    boundary = "pdfquay-metadata-smoke-boundary"
    chunks: list[bytes] = []
    for name, value in (fields or {}).items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    if filename is not None:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                contents or b"",
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        f"{url}{route}",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def wait_until_ready(url: str) -> None:
    deadline = time.monotonic() + 10
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError) as error:
            last_error = error
            time.sleep(0.05)
    raise AssertionError(f"The local Flask app did not start: {last_error}")


def assert_chinese_error(
    url: str,
    route: str,
    *,
    expected_error: str,
    fields: dict[str, str] | None = None,
    filename: str | None = None,
    contents: bytes | None = None,
) -> None:
    status, body, headers = post_multipart(
        url, route, fields=fields, filename=filename, contents=contents
    )
    assert status == 400, (route, status, body.decode(errors="replace"))
    assert headers.get_content_type() == "application/json", headers
    error = json.loads(body).get("error", "")
    assert error == expected_error, error


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pdfquay-metadata-") as temporary:
        source = Path(temporary) / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).hexdigest()
        with pymupdf.open(stream=source_bytes, filetype="pdf") as original:
            original_page_count = original.page_count
            original_page_texts = [page.get_text() for page in original]

        server = make_server("127.0.0.1", 0, create_app(), threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}"
        try:
            wait_until_ready(url)
            status, body, headers = post_multipart(
                url,
                "/api/metadata/info",
                filename=source.name,
                contents=source_bytes,
            )
            assert status == 200, (status, body.decode(errors="replace"))
            assert headers.get_content_type() == "application/json", headers
            metadata = json.loads(body)["metadata"]
            assert metadata["Title"] == "Original title", metadata
            assert metadata["Author"] == "Original author", metadata
            assert metadata["Subject"] == "Keep this subject", metadata

            updates = {"Title": "Updated title", "Author": "Updated author"}
            status, edited_bytes, headers = post_multipart(
                url,
                "/api/metadata/edit",
                fields={"updates": json.dumps(updates)},
                filename=source.name,
                contents=source_bytes,
            )
            assert status == 200, (status, edited_bytes.decode(errors="replace"))
            assert headers.get_content_type() == "application/pdf", headers
            with pymupdf.open(stream=edited_bytes, filetype="pdf") as edited:
                assert edited.page_count == original_page_count, edited.page_count
                edited_page_texts = [page.get_text() for page in edited]
                assert edited_page_texts == original_page_texts, edited_page_texts
                assert edited.metadata["title"] == updates["Title"], edited.metadata
                assert edited.metadata["author"] == updates["Author"], edited.metadata
                assert edited.metadata["subject"] == "Keep this subject", edited.metadata

            for route in ("/api/metadata/info", "/api/metadata/edit"):
                assert_chinese_error(
                    url, route, expected_error="请先选择一个 PDF 文件。"
                )
                assert_chinese_error(
                    url,
                    route,
                    expected_error="无法读取 PDF，请选择有效的 PDF 文件。",
                    fields={"updates": json.dumps(updates)},
                    filename="invalid.pdf",
                    contents=b"not a PDF",
                )
            assert_chinese_error(
                url,
                "/api/metadata/edit",
                expected_error="元数据值不能为空。",
                fields={"updates": json.dumps({"Title": ""})},
                filename=source.name,
                contents=source_bytes,
            )
            assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            assert not thread.is_alive(), "The local Flask server did not stop"

    print("PDFQuay metadata HTTP smoke test passed")
    print(
        "Edited title and author; preserved subject, pages, text, and original SHA-256"
    )
    print("Missing, invalid-upload, and empty-value errors contain Simplified Chinese")


if __name__ == "__main__":
    main()
