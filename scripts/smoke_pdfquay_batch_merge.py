"""通过真实 HTTP 服务冒烟检查批量 PDF 合并与下载。"""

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
import urllib.parse
import urllib.request
from pathlib import Path

import pymupdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
SOURCES = (
    ("A", "batch-first.pdf", 2),
    ("B", "batch-second.pdf", 3),
)
UPLOAD_ORDER = ("B", "A")
BOUNDARY = "pdfquay-batch-merge-smoke-boundary"
EXPECTED_DOWNLOAD_NAME = "已合并_合并文档.pdf"


def create_pdf(path: Path, marker: str, page_count: int) -> None:
    """Create a small multi-page PDF whose page text identifies its source."""
    with pymupdf.open() as document:
        for page_number in range(1, page_count + 1):
            page = document.new_page()
            page.insert_text(
                (72, 72),
                f"PDFQUAY-BATCH-MERGE-SOURCE-{marker}-PAGE-{page_number}",
                fontsize=18,
            )
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read the URL printed by the real local development server."""
    if process.stdout is None:
        raise AssertionError("服务进程没有可读取的输出")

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
        "本机服务未能报告监听地址 "
        f"(退出状态：{process.poll()}): {output}"
    )


def merge_request(
    url: str, uploads: tuple[tuple[str, bytes], ...]
) -> tuple[int, bytes, object]:
    """POST repeated ``files`` fields and return status, body, and headers."""
    chunks: list[bytes] = []
    for filename, contents in uploads:
        chunks.extend(
            [
                f"--{BOUNDARY}\r\n".encode(),
                (
                    f'Content-Disposition: form-data; name="files"; '
                    f'filename="{filename}"\r\n'
                ).encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                contents,
                b"\r\n",
            ]
        )
    chunks.append(f"--{BOUNDARY}--\r\n".encode())

    request = urllib.request.Request(
        f"{url}/api/merge/download",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def downloaded_filename(headers: object) -> str:
    """Decode the UTF-8 filename from a Content-Disposition response header."""
    value = headers.get("Content-Disposition", "")
    encoded = re.search(r"filename\*=UTF-8''([^;]+)", value, re.IGNORECASE)
    if encoded:
        return urllib.parse.unquote(encoded.group(1))
    plain = re.search(r'filename="([^"]*)"|filename=([^;]+)', value, re.IGNORECASE)
    if plain:
        return (plain.group(1) or plain.group(2)).strip()
    return ""


def page_markers(pdf_bytes: bytes) -> list[str]:
    """Extract the source/page marker from every page with pypdf."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    markers: list[str] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(
            r"PDFQUAY-BATCH-MERGE-SOURCE-([AB])-PAGE-(\d+)\b", text
        )
        assert len(matches) == 1, (text, matches)
        markers.append(f"{matches[0][0]}-{matches[0][1]}")
    return markers


def stop_server(process: subprocess.Popen[bytes]) -> None:
    """Stop the server process even if graceful termination takes too long."""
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
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-batch-merge-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)

        source_paths = {
            marker: root / filename for marker, filename, _page_count in SOURCES
        }
        source_bytes: dict[str, bytes] = {}
        source_hashes: dict[str, str] = {}
        expected_markers: list[str] = []
        page_counts = {marker: page_count for marker, _filename, page_count in SOURCES}
        for marker, _filename, page_count in SOURCES:
            path = source_paths[marker]
            create_pdf(path, marker, page_count)
            source_bytes[marker] = path.read_bytes()
            source_hashes[marker] = hashlib.sha256(source_bytes[marker]).hexdigest()
        for marker in UPLOAD_ORDER:
            expected_markers.extend(
                f"{marker}-{page_number}"
                for page_number in range(1, page_counts[marker] + 1)
            )

        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            uploads = tuple(
                (source_paths[marker].name, source_bytes[marker])
                for marker in UPLOAD_ORDER
            )
            status, downloaded, headers = merge_request(url, uploads)
            assert status == 200, (status, downloaded.decode(errors="replace"))
            assert headers.get_content_type() == "application/pdf"
            assert downloaded_filename(headers) == EXPECTED_DOWNLOAD_NAME, headers

            reader = PdfReader(io.BytesIO(downloaded))
            assert len(reader.pages) == sum(page_counts.values()), len(reader.pages)
            assert page_markers(downloaded) == expected_markers

            for marker, path in source_paths.items():
                assert hashlib.sha256(path.read_bytes()).hexdigest() == source_hashes[marker]
                assert path.read_bytes() == source_bytes[marker]
        finally:
            stop_server(process)

        assert not any(server_temporary.iterdir()), "服务遗留了临时文件"

    print("PDFQuay 批量合并 HTTP 冒烟测试通过")


if __name__ == "__main__":
    main()
