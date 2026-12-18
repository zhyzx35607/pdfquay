"""Exercise multi-range PDF splitting through the local HTTP application."""

from __future__ import annotations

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
import zipfile
from pathlib import Path

import pymupdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
PAGE_COUNT = 8
SPLITS = (("1-2", [1, 2]), ("4,6-7", [4, 6, 7]), ("8", [8]))


def create_pdf(path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page()
            page.insert_text((72, 72), f"PDFQUAY-SPLIT-PAGE-{page_number}", fontsize=18)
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


def split_request(
    url: str,
    filename: str,
    contents: bytes,
    ranges: tuple[tuple[str, list[int]], ...],
) -> tuple[int, bytes, object]:
    boundary = "pdfquay-split-ranges-smoke-boundary"
    chunks = [
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
        b"Content-Type: application/pdf\r\n\r\n",
        contents,
        b"\r\n",
    ]
    for range_spec, _expected_pages in ranges:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                b'Content-Disposition: form-data; name="ranges"\r\n\r\n',
                range_spec.encode(),
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())

    request = urllib.request.Request(
        f"{url}/api/split/download",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def page_markers(pdf_bytes: bytes) -> list[int]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    markers: list[int] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        matches = re.findall(r"PDFQUAY-SPLIT-PAGE-(\d+)\b", text)
        assert len(matches) == 1, (text, matches)
        markers.append(int(matches[0]))
    return markers


def main() -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH", "")))
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-split-ranges-", dir=environment.get("TMPDIR")
    ) as temporary:
        root = Path(temporary)
        server_temporary = root / "server-temp"
        server_temporary.mkdir()
        environment["TMPDIR"] = str(server_temporary)

        source = root / "smoke-source.pdf"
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
            status, archive_bytes, headers = split_request(
                url, source.name, source_bytes, SPLITS
            )
            assert status == 200, (status, archive_bytes.decode(errors="replace"))
            assert headers.get_content_type() == "application/zip"

            expected_names = [
                f"smoke-source_{index:02d}.pdf"
                for index in range(1, len(SPLITS) + 1)
            ]
            with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
                assert archive.namelist() == expected_names, archive.namelist()
                for member_name, (_range_spec, expected_pages) in zip(
                    expected_names, SPLITS, strict=True
                ):
                    downloaded_pdf = archive.read(member_name)
                    reader = PdfReader(io.BytesIO(downloaded_pdf))
                    assert len(reader.pages) == len(expected_pages), member_name
                    assert page_markers(downloaded_pdf) == expected_pages, member_name

            for range_spec, expected_error in (
                ("1,,2", "无效的页码范围：''。请使用 1、2-4 这样的格式。"),
                ("9", "页码 9 超出 PDF 的总页数 8。"),
            ):
                status, error_bytes, headers = split_request(
                    url, source.name, source_bytes, ((range_spec, []),)
                )
                assert status == 400, (status, error_bytes.decode(errors="replace"))
                assert headers.get_content_type() == "application/json"
                error = json.loads(error_bytes)
                assert error.get("error") == expected_error, error

            assert source.read_bytes() == source_bytes
        finally:
            try:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            finally:
                if process.stdout is not None:
                    process.stdout.close()

    print("PDFQuay 按页码拆分 HTTP 冒烟检查通过")


if __name__ == "__main__":
    main()
