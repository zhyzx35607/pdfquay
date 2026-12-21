#!/usr/bin/env python3
"""Generate synthetic PDFs for checking whole-file merge ordering."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


SAMPLE_FILES = ("A", "B", "C")
PAGE_COUNT = 2
PAGE_WIDTH = 612
PAGE_HEIGHT = 792


def create_sample(output_path: Path, file_label: str) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            page.draw_rect(
                pymupdf.Rect(40, 40, PAGE_WIDTH - 40, PAGE_HEIGHT - 40),
                color=(0.10, 0.28, 0.52),
                width=3,
            )
            page.insert_textbox(
                pymupdf.Rect(56, 84, PAGE_WIDTH - 56, 120),
                "脱敏演示样例 · 不含真实数据",
                fontname="china-s",
                fontsize=18,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.10, 0.28, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(48, 300, PAGE_WIDTH - 48, 410),
                f"PDFQUAY-MERGE-{file_label}-{page_number}",
                fontname="helv",
                fontsize=30,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.10, 0.28, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(72, 650, PAGE_WIDTH - 72, 690),
                f"SYNTHETIC SAMPLE · FILE {file_label} · PAGE {page_number}",
                fontname="helv",
                fontsize=13,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.3, 0.3, 0.3),
            )

        document.save(output_path, garbage=4, deflate=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="在指定的仓库外目录生成三份合并顺序演示 PDF。"
    )
    parser.add_argument(
        "output_dir",
        type=Path,
        metavar="输出目录",
        help="保存生成 PDF 的仓库外目录",
    )
    arguments = parser.parse_args()
    output_dir = arguments.output_dir.resolve()
    repository_root = Path(__file__).resolve().parents[2]
    if output_dir == repository_root or repository_root in output_dir.parents:
        parser.error("输出目录必须位于仓库目录之外。")

    output_dir.mkdir(parents=True, exist_ok=True)
    output_paths = [output_dir / f"merge_{file_label}.pdf" for file_label in SAMPLE_FILES]
    existing_paths = [path for path in output_paths if path.exists()]
    if existing_paths:
        existing_names = ", ".join(str(path) for path in existing_paths)
        parser.error(f"为避免覆盖文件，请先移除已有样例：{existing_names}")

    for output_path, file_label in zip(output_paths, SAMPLE_FILES, strict=True):
        create_sample(output_path, file_label)

    print(f"已在 {output_dir} 生成三份合成演示 PDF。")


if __name__ == "__main__":
    main()
