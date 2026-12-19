"""Exercise PDF page numbering through the local HTTP application."""

from __future__ import annotations

import json
import os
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

PAGE_COUNT = 4
START_NUMBER = 37


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=612, height=792)
            page.insert_text(
                (72, 72), f"PDFQUAY-NUMBER-PAGE-{page_number}", fontsize=18
            )
        document.save(path)


def post_multipart(
    url: str,
    *,
    fields: dict[str, str] | None = None,
    filename: str | None = None,
    contents: bytes | None = None,
) -> tuple[int, bytes, object]:
    boundary = "pdfquay-page-number-smoke-boundary"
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
        f"{url}/api/number-pages",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def assert_chinese_error(
    url: str,
    *,
    expected: str,
    filename: str | None = None,
    contents: bytes | None = None,
) -> None:
    status, body, headers = post_multipart(
        url, filename=filename, contents=contents
    )
    assert status == 400, (status, body.decode(errors="replace"))
    assert headers.get_content_type() == "application/json", headers
    error = json.loads(body).get("error", "")
    assert expected in error, error
    assert any("\u4e00" <= character <= "\u9fff" for character in error), error


def assert_numbered_pdf(pdf_bytes: bytes) -> None:
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        assert document.page_count == PAGE_COUNT, document.page_count
        for index, page in enumerate(document, start=1):
            text = page.get_text()
            marker = f"PDFQUAY-NUMBER-PAGE-{index}"
            expected_number = str(START_NUMBER + index - 1)
            assert marker in text, (index, text)

            spans = [
                span
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line["spans"]
                if "".join(span["text"].split()) == expected_number
            ]
            assert len(spans) == 1, (expected_number, text)
            x0, y0, x1, _y1 = spans[0]["bbox"]
            assert x0 > page.rect.width * 0.75, (expected_number, spans[0]["bbox"])
            assert x1 > page.rect.width * 0.9, (expected_number, spans[0]["bbox"])
            assert y0 > page.rect.height * 0.75, (expected_number, spans[0]["bbox"])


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


def main() -> None:
    with tempfile.TemporaryDirectory(
        prefix="pdfquay-page-number-", dir=os.environ.get("TMPDIR")
    ) as temporary:
        source = Path(temporary) / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()

        server = make_server("127.0.0.1", 0, create_app(), threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}"
        try:
            wait_until_ready(url)
            status, numbered_bytes, headers = post_multipart(
                url,
                fields={"position": "right", "start": str(START_NUMBER)},
                filename=source.name,
                contents=source_bytes,
            )
            assert status == 200, (status, numbered_bytes.decode(errors="replace"))
            assert headers.get_content_type() == "application/pdf", headers
            assert_numbered_pdf(numbered_bytes)

            assert_chinese_error(url, expected="请先选择一个 PDF 文件。")
            assert_chinese_error(
                url,
                filename="empty.pdf",
                contents=b"",
                expected="无法读取 PDF，请选择有效的 PDF 文件。",
            )
            assert_chinese_error(
                url,
                filename="invalid.pdf",
                contents=b"not a PDF",
                expected="无法读取 PDF，请选择有效的 PDF 文件。",
            )
            assert source.read_bytes() == source_bytes
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            assert not thread.is_alive(), "The local Flask server did not stop"

    print("PDFQuay 页码 HTTP 冒烟检查通过")


if __name__ == "__main__":
    main()
