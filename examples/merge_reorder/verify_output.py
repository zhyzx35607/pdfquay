#!/usr/bin/env python3
"""Verify a downloaded, page-reordered PDF with pypdf."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from pypdf import PdfReader


PAGE_MARKER = re.compile(r"PDFQUAY-MERGE-REORDER-([AB])-(\d+)\b")
EXPECTED_INPUTS = {
    "merge_A.pdf": [("A", 1), ("A", 2)],
    "merge_B.pdf": [("B", 1), ("B", 2), ("B", 3)],
}
EXPECTED_OUTPUT = [("B", 1), ("A", 1), ("B", 2), ("A", 2), ("B", 3)]


def page_markers(pdf_path: Path) -> list[tuple[str, int]]:
    reader = PdfReader(pdf_path)
    markers: list[tuple[str, int]] = []
    for page_number, page in enumerate(reader.pages, start=1):
        matches = PAGE_MARKER.findall(page.extract_text() or "")
        if len(matches) != 1:
            raise ValueError(
                f"{pdf_path.name} 第 {page_number} 页应恰好包含一个合成标记，"
                f"实际找到 {len(matches)} 个。"
            )
        label, source_page = matches[0]
        markers.append((label, int(source_page)))
    return markers


def main() -> None:
    parser = argparse.ArgumentParser(
        description="检查示例输入 PDF 页数、页面标记和重排后的下载文件。"
    )
    parser.add_argument("samples_dir", type=Path, metavar="样例目录")
    parser.add_argument("output_pdf", type=Path, metavar="下载结果.pdf")
    arguments = parser.parse_args()

    for filename, expected in EXPECTED_INPUTS.items():
        actual = page_markers(arguments.samples_dir / filename)
        if len(actual) != len(expected):
            raise SystemExit(
                f"输入 {filename} 页数校验失败：预期 {len(expected)} 页，"
                f"实际 {len(actual)} 页。"
            )
        if actual != expected:
            raise SystemExit(
                f"输入 {filename} 校验失败：预期 {expected}，实际 {actual}。"
            )

    actual_output = page_markers(arguments.output_pdf)
    if len(actual_output) != len(EXPECTED_OUTPUT):
        raise SystemExit(
            f"合并结果页数校验失败：预期 {len(EXPECTED_OUTPUT)} 页，"
            f"实际 {len(actual_output)} 页。"
        )
    if actual_output != EXPECTED_OUTPUT:
        raise SystemExit(
            f"合并结果页序或内容不符：预期 {EXPECTED_OUTPUT}，实际 {actual_output}。"
        )

    print(
        "验证通过：merge_A.pdf 为 2 页、merge_B.pdf 为 3 页；"
        "合并结果为 5 页，标记顺序 B-1、A-1、B-2、A-2、B-3。"
    )


if __name__ == "__main__":
    main()
