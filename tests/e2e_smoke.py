"""真实 CLI 与本地 HTTP 服务冒烟验证。"""

from __future__ import annotations

import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
CLI = [shutil.which("pdfquay") or sys.executable]
if CLI[0] == sys.executable:
    CLI.extend(["-m", "pdfquay"])


def create_pdf(path: Path, markers: list[str]) -> None:
    document = canvas.Canvas(str(path))
    for marker in markers:
        document.drawString(72, 720, marker)
        document.showPage()
    document.save()


def page_texts(data: bytes) -> list[str]:
    return [page.extract_text().strip() for page in PdfReader(BytesIO(data)).pages]


def run_cli(*arguments: str, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(
        [*CLI, *arguments],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode:
        raise AssertionError(
            f"CLI 命令失败：{' '.join(arguments)}\n{result.stdout}\n{result.stderr}"
        )


def read_server_url(process: subprocess.Popen[str]) -> str:
    if process.stdout is None:
        raise AssertionError("服务未提供标准输出")
    deadline = time.monotonic() + 10
    output: list[str] = []
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 0.25)
        if not ready:
            if process.poll() is not None:
                break
            continue
        line = process.stdout.readline()
        output.append(line)
        match = re.search(r"http://127\.0\.0\.1:(\d+)", line)
        if match:
            return match.group(0)
    raise AssertionError(f"本地服务未及时输出访问地址：{''.join(output)}")


def multipart_request(url: str, files: list[tuple[str, bytes]]) -> bytes:
    boundary = "pdfquay-smoke-boundary"
    chunks: list[bytes] = []
    for filename, contents in files:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                (
                    f'Content-Disposition: form-data; name="files[]"; '
                    f'filename="{filename}"\r\n'
                ).encode(),
                b"Content-Type: application/pdf\r\n\r\n",
                contents,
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
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status != 200:
                raise AssertionError(f"网页合并接口返回 HTTP {response.status}")
            if "application/pdf" not in response.headers.get("Content-Type", ""):
                raise AssertionError("网页合并接口没有返回 PDF")
            return response.read()
    except urllib.error.HTTPError as error:
        raise AssertionError(
            f"网页合并接口返回 HTTP {error.code}：{error.read().decode(errors='replace')}"
        ) from error


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pdfquay-e2e-") as temporary:
        root = Path(temporary)
        first = root / "第一份.pdf"
        second = root / "第二份.pdf"
        create_pdf(first, ["A-ONE", "A-TWO", "A-THREE"])
        create_pdf(second, ["B-ONE", "B-TWO"])
        original_first = first.read_bytes()

        merged = root / "合并结果.pdf"
        run_cli("merge", "-o", str(merged), str(first), str(second))
        assert page_texts(merged.read_bytes()) == [
            "A-ONE",
            "A-TWO",
            "A-THREE",
            "B-ONE",
            "B-TWO",
        ]

        extracted = root / "提取结果.pdf"
        run_cli("extract", str(first), "-o", str(extracted), "--pages", "3,1")
        assert page_texts(extracted.read_bytes()) == ["A-THREE", "A-ONE"]

        split_dir = root / "拆分结果"
        run_cli("split", str(first), "-o", str(split_dir), "--ranges", "1-2,3")
        split_files = sorted(split_dir.glob("*.pdf"))
        assert [len(PdfReader(str(path)).pages) for path in split_files] == [2, 1]
        assert [page_texts(path.read_bytes()) for path in split_files] == [
            ["A-ONE", "A-TWO"],
            ["A-THREE"],
        ]

        rotated = root / "旋转结果.pdf"
        run_cli(
            "rotate",
            str(first),
            "-o",
            str(rotated),
            "--pages",
            "1,3",
            "--angle",
            "90",
        )
        rotation_reader = PdfReader(str(rotated))
        assert [int(page.rotation) for page in rotation_reader.pages] == [90, 0, 90]
        assert first.read_bytes() == original_first

        temporary_root = root / "server-temp"
        temporary_root.mkdir()
        environment = os.environ.copy()
        environment["TMPDIR"] = str(temporary_root)
        process = subprocess.Popen(
            [*CLI, "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        try:
            url = read_server_url(process)
            with urllib.request.urlopen(f"{url}/", timeout=10) as response:
                interface = response.read().decode("utf-8")
                assert "合并" in interface and "拆分" in interface
                assert 'src="http' not in interface and 'href="http' not in interface

            web_result = multipart_request(
                url,
                [(first.name, first.read_bytes()), (second.name, second.read_bytes())],
            )
            assert page_texts(web_result) == [
                "A-ONE",
                "A-TWO",
                "A-THREE",
                "B-ONE",
                "B-TWO",
            ]
            assert list(temporary_root.iterdir()) == []
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()

    print("PDFQuay CLI 与本地网页端到端冒烟验证通过")


if __name__ == "__main__":
    main()
