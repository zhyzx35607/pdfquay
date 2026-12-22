#!/usr/bin/env python3
"""Generate a labeled PDF fixture for the selected-page rotation tool."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


PAGE_ROTATIONS = (0, 90, 0, 90, 0)
PAGE_WIDTH = 612
PAGE_HEIGHT = 792
MARKER_TEMPLATE = "PDFQUAY-SELECTED-ROTATION-PAGE-{page_number}"


def create_sample(output_path: Path) -> None:
    """Create five synthetic pages with visible markers and source rotations."""
    with pymupdf.open() as document:
        page_count = len(PAGE_ROTATIONS)
        for page_number, source_rotation in enumerate(PAGE_ROTATIONS, start=1):
            page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            marker = MARKER_TEMPLATE.format(page_number=page_number)
            page.draw_rect(
                pymupdf.Rect(38, 38, PAGE_WIDTH - 38, PAGE_HEIGHT - 38),
                color=(0.08, 0.25, 0.52),
                width=3,
            )
            page.insert_text(
                (72, 92),
                marker,
                fontname="helv",
                fontsize=22,
                color=(0.08, 0.25, 0.52),
            )
            page.draw_line(
                pymupdf.Point(72, 118),
                pymupdf.Point(PAGE_WIDTH - 72, 118),
                color=(0.08, 0.25, 0.52),
                width=1.5,
            )
            page.insert_text(
                (72, 154),
                f"SOURCE-ROTATION={source_rotation}-DEGREES",
                fontname="helv",
                fontsize=15,
                color=(0.25, 0.25, 0.25),
            )
            page.insert_textbox(
                pymupdf.Rect(72, 280, PAGE_WIDTH - 72, 410),
                f"PAGE {page_number} OF {page_count}",
                fontname="helv",
                fontsize=42,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.08, 0.25, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(72, 650, PAGE_WIDTH - 72, 686),
                "SYNTHETIC SAMPLE - NO REAL DATA",
                fontname="helv",
                fontsize=14,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.25, 0.25, 0.25),
            )
            if source_rotation:
                page.set_rotation(source_rotation)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        document.save(output_path, garbage=4, deflate=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成用于验证指定页面旋转的五页 PDF。")
    parser.add_argument(
        "output",
        type=Path,
        metavar="输出路径",
        help="生成的 PDF 保存路径（必须位于仓库之外）",
    )
    arguments = parser.parse_args()
    output_path = arguments.output.resolve()
    repository_root = Path(__file__).resolve().parents[2]
    if output_path == repository_root or repository_root in output_path.parents:
        parser.error("输出文件必须位于仓库目录之外。")
    if output_path.exists():
        parser.error(f"为避免覆盖已有样例，请先移除：{output_path}")

    create_sample(output_path)
    print(f"已生成 {len(PAGE_ROTATIONS)} 页的旋转样例 PDF：{output_path}")


if __name__ == "__main__":
    main()
