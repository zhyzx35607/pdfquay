"""Exercise PDF merge and page numbering through the CLI and local service."""

from __future__ import annotations

import hashlib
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

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "pdfquay"]
POSITIONS = ("left", "center", "right")
FORMATS = ("number", "fraction")
START = 7
SKIP = 1


def create_pdf(path: Path) -> None:
    """Create a small mixed-size PDF with cropped and rotated pages."""
    with pymupdf.open() as document:
        for index, (width, height, rotation) in enumerate(
            (
                (595, 842, 0),
                (842, 595, 0),
                (500, 720, 90),
                (420, 600, 180),
                (400, 560, 270),
            )
        ):
            page = document.new_page(width=width, height=height)
            page.insert_text((72, 100), f"BODY-PAGE-{index + 1}", fontsize=18)
            page.draw_rect((80, 150, 220, 240), color=(0.1, 0.4, 0.8), fill=(0.8, 0.9, 1))
            if index == 4:
                page.set_cropbox(pymupdf.Rect(20, 20, width - 20, height - 20))
            page.set_rotation(rotation)
        document.save(path)


def create_merge_pdf(path: Path, label: str) -> None:
    with pymupdf.open() as document:
        for index in range(2):
            page = document.new_page()
            page.insert_text((72, 100), f"{label}-PAGE-{index + 1}")
        document.save(path)


def run_cli(*arguments: str, env: dict[str, str]) -> None:
    result = subprocess.run(
        [*CLI, *arguments],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise AssertionError(
            f"CLI command failed: {' '.join(arguments)}\n{result.stdout}\n{result.stderr}"
        )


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
        f"The local service did not report its URL: {output}"
    )


def request_form(
    url: str,
    endpoint: str,
    filename: str,
    contents: bytes,
    fields: dict[str, str] | None = None,
) -> tuple[bytes, object]:
    boundary = "pdfquay-number-pages-smoke-boundary"
    chunks = [
        f"--{boundary}\r\n".encode(),
        (
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        ).encode(),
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
            return response.read(), response.headers
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise AssertionError(f"{endpoint} returned HTTP {error.code}: {detail}") from error


def request_merge(url: str, files: list[Path]) -> tuple[bytes, object]:
    boundary = "pdfquay-merge-smoke-boundary"
    chunks = []
    for path in files:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                (
                    f'Content-Disposition: form-data; name="files"; '
                    f'filename="{path.name}"\r\n'
                ).encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                path.read_bytes(),
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        f"{url}/api/merge",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read(), response.headers
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise AssertionError(f"/api/merge returned HTTP {error.code}: {detail}") from error


def assert_merged_pdf(path: Path, labels: list[str]) -> None:
    with pymupdf.open(path) as document:
        actual = [page.get_text().strip() for page in document]
    expected = [f"{label}-PAGE-{index}" for label in labels for index in (1, 2)]
    assert actual == expected, (actual, expected)


def assert_numbered_pdf(
    source_bytes: bytes,
    output_bytes: bytes,
    *,
    position: str,
    number_format: str,
    start: int = START,
    skip: int = SKIP,
) -> None:
    with (
        pymupdf.open(stream=source_bytes, filetype="pdf") as source,
        pymupdf.open(stream=output_bytes, filetype="pdf") as output,
    ):
        assert output.page_count == source.page_count
        for index, (before, after) in enumerate(zip(source, output)):
            assert after.mediabox == before.mediabox
            assert after.cropbox == before.cropbox
            assert after.rect == before.rect
            assert after.rotation == before.rotation

            before_words = before.get_text("words")
            after_words = after.get_text("words")
            assert after_words[: len(before_words)] == before_words
            body_clip = pymupdf.Rect(0, 0, after.rect.width, after.rect.height - 45)
            before_pixels = before.get_pixmap(clip=body_clip, alpha=False).samples
            after_pixels = after.get_pixmap(clip=body_clip, alpha=False).samples
            assert after_pixels == before_pixels, (index, "body rendering changed")

            expected = None if index < skip else str(start + index - skip)
            if expected is not None and number_format == "fraction":
                expected += f"/{source.page_count}"
            labels = after_words[len(before_words) :]
            if expected is None:
                assert not labels, (index, labels)
                assert after.get_pixmap().samples == before.get_pixmap().samples
                continue

            assert len(labels) == 1 and labels[0][4] == expected, (index, labels, expected)
            box = pymupdf.Rect(labels[0][:4]) * after.rotation_matrix
            width, height = after.rect.width, after.rect.height
            assert box.y0 > height - 45, (index, box, after.rect)
            if position == "left":
                assert abs(box.x0 - 24) < 0.1, (index, box)
            elif position == "center":
                assert abs((box.x0 + box.x1) / 2 - width / 2) < 0.1, (index, box)
            else:
                assert abs(box.x1 - (width - 24)) < 0.1, (index, box)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pdfquay-number-pages-") as temporary:
        root = Path(temporary)
        source = root / "source.pdf"
        create_pdf(source)
        source_bytes = source.read_bytes()
        source_hash = hashlib.sha256(source_bytes).digest()
        temporary_root = root / "server-temp"
        temporary_root.mkdir()
        environment = os.environ.copy()
        environment["TMPDIR"] = str(temporary_root)

        first = root / "first.pdf"
        second = root / "second.pdf"
        create_merge_pdf(first, "FIRST")
        create_merge_pdf(second, "SECOND")
        cli_merge = root / "cli-merged.pdf"
        run_cli("merge", str(second), str(first), "-o", str(cli_merge), env=environment)
        assert_merged_pdf(cli_merge, ["SECOND", "FIRST"])

        for position in POSITIONS:
            for number_format in FORMATS:
                output = root / f"cli-{position}-{number_format}.pdf"
                run_cli(
                    "number-pages",
                    str(source),
                    "-o",
                    str(output),
                    "--position",
                    position,
                    "--format",
                    number_format,
                    "--start",
                    str(START),
                    "--skip",
                    str(SKIP),
                    env=environment,
                )
                assert_numbered_pdf(
                    source_bytes,
                    output.read_bytes(),
                    position=position,
                    number_format=number_format,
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
            with urllib.request.urlopen(f"{url}/", timeout=10) as response:
                interface = response.read().decode("utf-8")
                assert "给 PDF 加上页码" in interface
                assert "/static/app.js" in interface
            with urllib.request.urlopen(f"{url}/static/app.js", timeout=10) as response:
                frontend_script = response.read().decode("utf-8")
                assert "/api/preview" in frontend_script
                assert "/api/number-pages" in frontend_script
                assert "button.dataset.mergeAction = action" in frontend_script
                assert 'data.append("files", file, file.name)' in frontend_script

            with urllib.request.urlopen(url, timeout=10) as response:
                interface = response.read().decode("utf-8")
                assert 'id="merge-file-input"' in interface
                assert 'id="merge-download"' in interface
                assert "可使用上下箭头调整" in interface

            web_merge, merge_headers = request_merge(url, [second, first])
            assert merge_headers.get_content_type() == "application/pdf"
            assert "attachment" in merge_headers.get("Content-Disposition", "").lower()
            web_merge_path = root / "web-merged.pdf"
            web_merge_path.write_bytes(web_merge)
            assert_merged_pdf(web_merge_path, ["SECOND", "FIRST"])

            info_bytes, info_headers = request_form(url, "/api/info", source.name, source_bytes)
            assert "application/json" in info_headers.get("Content-Type", "")
            assert json.loads(info_bytes) == {"pages": 5}

            for position in POSITIONS:
                for number_format in FORMATS:
                    options = {
                        "position": position,
                        "format": number_format,
                        "start": str(START),
                        "skip": str(SKIP),
                    }
                    preview_fields = {**options, "page": "1"}
                    preview, preview_headers = request_form(
                        url, "/api/preview", source.name, source_bytes, preview_fields
                    )
                    assert preview_headers.get_content_type() == "image/png"
                    assert preview.startswith(b"\x89PNG\r\n\x1a\n")

                    download, download_headers = request_form(
                        url, "/api/number-pages", source.name, source_bytes, options
                    )
                    assert download_headers.get_content_type() == "application/pdf"
                    assert_numbered_pdf(
                        source_bytes,
                        download,
                        position=position,
                        number_format=number_format,
                    )
                    with pymupdf.open(stream=download, filetype="pdf") as numbered:
                        scale = 1200 / numbered[1].rect.width
                        expected_preview = numbered[1].get_pixmap(
                            matrix=pymupdf.Matrix(scale, scale), alpha=False
                        ).tobytes("png")
                    assert preview == expected_preview

            assert source.read_bytes() == source_bytes
            assert hashlib.sha256(source.read_bytes()).digest() == source_hash
            assert not list(temporary_root.iterdir())
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout:
                process.stdout.close()

    print("PDFQuay number-pages and PDF merge CLI/local web smoke test passed")


if __name__ == "__main__":
    main()
