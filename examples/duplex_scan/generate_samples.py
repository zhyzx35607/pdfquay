#!/usr/bin/env python3
"""在仓库外生成带可提取页码标记的双面扫描 PDF 样例。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


PAGE_WIDTH = 612
PAGE_HEIGHT = 792
SAMPLES = {
    "front_scan.pdf": ("FRONT", (1, 3, 5)),
    "back_scan_reverse.pdf": ("BACK", (6, 4, 2)),
    "back_scan_normal.pdf": ("BACK", (2, 4, 6)),
}


def create_sample(output_path: Path, side: str, page_markers: tuple[int, ...]) -> None:
    with pymupdf.open() as document:
        for marker in page_markers:
            page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            page.draw_rect(
                pymupdf.Rect(38, 38, PAGE_WIDTH - 38, PAGE_HEIGHT - 38),
                color=(0.08, 0.25, 0.52),
                width=3,
            )
            page.insert_textbox(
                pymupdf.Rect(56, 72, PAGE_WIDTH - 56, 112),
                "合成双面扫描样例 · 不含真实数据",
                fontname="china-s",
                fontsize=18,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.08, 0.25, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(52, 285, PAGE_WIDTH - 52, 420),
                f"PDFQUAY-DUPLEX-{side}-PAGE-{marker}",
                fontname="helv",
                fontsize=26,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.08, 0.25, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(72, 650, PAGE_WIDTH - 72, 690),
                f"SOURCE PDF PAGE {page.number + 1}",
                fontname="helv",
                fontsize=14,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.25, 0.25, 0.25),
            )
        document.save(output_path, garbage=4, deflate=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="在仓库外生成正面、背面正序和背面倒序扫描 PDF 样例。"
    )
    parser.add_argument(
        "output_dir",
        type=Path,
        metavar="输出目录",
        help="保存生成 PDF 的仓库外目录；已有同名文件时会拒绝覆盖",
    )
    output_dir = parser.parse_args().output_dir.resolve()
    repository_root = Path(__file__).resolve().parents[2]
    if output_dir == repository_root or repository_root in output_dir.parents:
        parser.error("输出目录必须位于仓库目录之外。")

    output_dir.mkdir(parents=True, exist_ok=True)
    output_paths = [output_dir / name for name in SAMPLES]
    existing_paths = [path for path in output_paths if path.exists()]
    if existing_paths:
        names = "、".join(str(path) for path in existing_paths)
        parser.error(f"为避免覆盖文件，请先移除已有样例：{names}")

    for output_path, (side, page_markers) in zip(
        output_paths, SAMPLES.values(), strict=True
    ):
        create_sample(output_path, side, page_markers)

    print(f"已在 {output_dir} 生成 3 份合成双面扫描 PDF。")


if __name__ == "__main__":
    main()
