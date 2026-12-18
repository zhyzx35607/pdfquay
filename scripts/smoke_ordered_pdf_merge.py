"""通过本机 HTTP 接口验证多 PDF 合并顺序。"""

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
SOURCES = (("A", "source-a.pdf"), ("B", "source-b.pdf"), ("C", "source-c.pdf"))
MERGE_ORDER = ("C", "A", "B")
BOUNDARY = "pdfquay-ordered-merge-smoke-boundary"


def create_pdf(path: Path, marker: str) -> None:
    """Create a one-page PDF with a searchable marker unique to its source."""
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), f"PDFQUAY-MERGE-SOURCE-{marker}", fontsize=18)
        document.save(path)


def read_server_url(process: subprocess.Popen[bytes]) -> str:
    """Read the development server URL printed by Flask."""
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


def request_merge(
    url: str,
    uploads: tuple[tuple[str, str, bytes], ...],
    endpoint: str = "/api/merge/download",
) -> tuple[int, bytes, object]:
    """POST repeated files fields and return the HTTP response."""
    chunks: list[bytes] = []
    for field_name, filename, contents in uploads:
        chunks.extend(
            [
                f"--{BOUNDARY}\r\n".encode(),
                (
                    f'Content-Disposition: form-data; name="{field_name}"; '
                    f'filename="{filename}"\r\n'
                ).encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                contents,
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


def error_detail(body: bytes) -> str:
    """Format an API error response for a concise assertion message."""
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return body.decode(errors="replace")
    if isinstance(payload, dict) and isinstance(payload.get("error"), str):
        return payload["error"]
    return str(payload)


def page_markers(pdf_bytes: bytes) -> list[str]:
    """Extract the unique source marker from each page in the merged PDF."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    markers: list[str] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-MERGE-SOURCE-([ABC])\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append(matches[0])
    return markers


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-ordered-merge-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)

        source_paths = {marker: root / filename for marker, filename in SOURCES}
        source_bytes: dict[str, bytes] = {}
        source_hashes: dict[str, bytes] = {}
        for marker, path in source_paths.items():
            create_pdf(path, marker)
            source_bytes[marker] = path.read_bytes()
            source_hashes[marker] = hashlib.sha256(source_bytes[marker]).digest()

        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            url = read_server_url(process)
            with urllib.request.urlopen(url, timeout=15) as response:
                homepage = response.read().decode("utf-8")
            assert response.status == 200
            assert (
                'id="merge-summary" aria-live="polite">'
                "选择至少两个 PDF 文件。</p>"
            ) in homepage

            status, empty_body, empty_headers = request_merge(url, ())
            assert status == 400, (status, error_detail(empty_body))
            assert empty_headers.get_content_type() == "application/json"
            empty_error = json.loads(empty_body).get("error")
            assert empty_error == "合并至少需要选择两个 PDF 文件。", empty_error

            uploads = tuple(
                ("files", source_paths[marker].name, source_bytes[marker])
                for marker in MERGE_ORDER
            )
            status, downloaded, headers = request_merge(url, uploads)
            assert status == 200, (status, error_detail(downloaded))
            assert headers.get_content_type() == "application/pdf"
            assert "attachment" in headers.get("Content-Disposition", "").lower()

            reader = PdfReader(io.BytesIO(downloaded))
            assert len(reader.pages) == len(MERGE_ORDER), len(reader.pages)
            assert page_markers(downloaded) == list(MERGE_ORDER)

            invalid_uploads = (
                ("files", "corrupt.pdf", b"this is not a PDF"),
                ("files", source_paths["A"].name, source_bytes["A"]),
            )
            status, invalid_info_body, invalid_info_headers = request_merge(
                url, invalid_uploads, "/api/merge/info"
            )
            assert status == 400, (status, error_detail(invalid_info_body))
            assert invalid_info_headers.get_content_type() == "application/json"
            invalid_info_error = json.loads(invalid_info_body).get("error", "")
            assert "corrupt.pdf" in invalid_info_error, invalid_info_error
            assert "无法读取 PDF" in invalid_info_error, invalid_info_error
            assert "请选择有效的 PDF 文件" in invalid_info_error, invalid_info_error

            status, invalid_body, invalid_headers = request_merge(
                url, invalid_uploads
            )
            assert status == 400, (status, error_detail(invalid_body))
            assert invalid_headers.get_content_type() == "application/json"
            error_payload = json.loads(invalid_body)
            assert isinstance(error_payload.get("error"), str)
            assert "corrupt.pdf" in error_payload["error"], error_payload
            assert "无法读取 PDF" in error_payload["error"], error_payload
            assert "请选择有效的 PDF 文件" in error_payload["error"], error_payload

            for marker, path in source_paths.items():
                current_bytes = path.read_bytes()
                assert hashlib.sha256(current_bytes).digest() == source_hashes[marker]
                assert current_bytes == source_bytes[marker]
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

        assert not any(server_temporary.iterdir()), "服务遗留了临时文件"

    print("PDFQuay 有序合并 HTTP 冒烟测试通过")


if __name__ == "__main__":
    main()
