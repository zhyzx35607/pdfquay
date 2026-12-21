#!/usr/bin/env python3
"""Generate a five-page PDF with unmistakable synthetic page labels."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


def create_sample(output_path: Path) -> None:
    document = pymupdf.open()
    for page_number in range(1, 6):
        page = document.new_page(width=612, height=792)
        page.draw_rect(
            pymupdf.Rect(40, 40, 572, 752),
            color=(0.72, 0.08, 0.08),
            width=4,
        )
        page.insert_textbox(
            pymupdf.Rect(64, 88, 548, 128),
            "脱敏演示样例 · 不含真实数据",
            fontname="china-s",
            fontsize=18,
            align=pymupdf.TEXT_ALIGN_CENTER,
            color=(0.65, 0.05, 0.05),
        )
        page.draw_line(
            pymupdf.Point(96, 160),
            pymupdf.Point(516, 160),
            color=(0.72, 0.08, 0.08),
            width=2,
        )
        page.insert_textbox(
            pymupdf.Rect(72, 300, 540, 405),
            f"PAGE-{page_number}",
            fontname="helv",
            fontsize=56,
            align=pymupdf.TEXT_ALIGN_CENTER,
            color=(0.65, 0.05, 0.05),
        )
        page.insert_textbox(
            pymupdf.Rect(120, 640, 492, 684),
            f"演示文档 第 {page_number} 页，共 5 页",
            fontname="china-s",
            fontsize=18,
            align=pymupdf.TEXT_ALIGN_CENTER,
            color=(0.25, 0.25, 0.25),
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_path, garbage=4, deflate=True)
    document.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="生成带 PAGE-1 至 PAGE-5 标识的脱敏演示 PDF")
    parser.add_argument("output", type=Path, help="新 PDF 的输出路径")
    arguments = parser.parse_args()
    create_sample(arguments.output)
    print(f"已生成 5 页脱敏演示 PDF：{arguments.output}")


if __name__ == "__main__":
    main()
