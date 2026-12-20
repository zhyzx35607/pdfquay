"""运行双面扫描交错合并的真实浏览器冒烟检查，并打印验收证据。"""

from __future__ import annotations

import json
from pathlib import Path

from smoke_pdf_duplex_reassemble import main


def _read_evidence(evidence: Path, name: str) -> object:
    return json.loads((evidence / name).read_text(encoding="utf-8"))


def _print_download_result(name: str, result: dict[str, object]) -> None:
    pages = result.get("pages", [])
    if not isinstance(pages, list):
        pages = []
    markers = "、".join(str(page.get("marker", "")) for page in pages)
    page_numbers = "、".join(str(page.get("output_page", "")) for page in pages)
    print(f"下载产物（{name}）：{result.get('path')}")
    print(f"  独立读取输出页码：{page_numbers}")
    print(f"  独立读取来源标记：{markers}")


def run() -> None:
    evidence = main()
    summary = _read_evidence(evidence, "parsed-results.json")
    http_log = _read_evidence(evidence, "http-log.json")
    if not isinstance(summary, dict) or not isinstance(http_log, list):
        raise AssertionError("冒烟证据格式无效")

    print(f"证据目录：{evidence}")
    print("实际 HTTP 请求：")
    for request in http_log:
        if not isinstance(request, dict):
            continue
        method = request.get("method", "")
        url = request.get("url", "")
        status = request.get("status", "")
        print(f"  {method} {url} -> HTTP {status}")

    downloads = summary.get("downloads", {})
    if not isinstance(downloads, dict):
        raise AssertionError("下载证据格式无效")
    for name in ("same_order", "reverse_order", "reverse_with_one_extra_front"):
        result = downloads.get(name)
        if isinstance(result, dict):
            _print_download_result(name, result)

    checks = summary.get("checks", {})
    if not isinstance(checks, dict):
        raise AssertionError("断言证据格式无效")
    print("关键断言：")
    for name, value in checks.items():
        print(f"  {name}: {'通过' if value else '失败'}")


if __name__ == "__main__":
    run()
