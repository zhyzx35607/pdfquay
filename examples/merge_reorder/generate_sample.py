#!/usr/bin/env python3
"""Generate synthetic PDFs for demonstrating cross-file page reordering."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


SAMPLE_PAGE_COUNTS = {"A": 2, "B": 3}
PAGE_WIDTH = 612
PAGE_HEIGHT = 792


def create_sample(output_path: Path, label: str, page_count: int) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, page_count + 1):
            page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            page.draw_rect(
                pymupdf.Rect(40, 40, PAGE_WIDTH - 40, PAGE_HEIGHT - 40),
                color=(0.10, 0.28, 0.52),
                width=3,
            )
            page.insert_text(
                (72, 100),
                "合成样例 · 不含真实数据",
                fontname="china-s",
                fontsize=14,
                color=(0.3, 0.3, 0.3),
            )
            page.insert_text(
                (72, 390),
                f"PDFQUAY-MERGE-REORDER-{label}-{page_number}",
                fontname="helv",
                fontsize=22,
                color=(0.10, 0.28, 0.52),
            )
            page.insert_text(
                (72, 680),
                f"文件 {label} · 第 {page_number} 页，共 {page_count} 页",
                fontname="china-s",
                fontsize=14,
                color=(0.3, 0.3, 0.3),
            )
        document.save(output_path, garbage=4, deflate=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="在仓库外生成两份页数不同的 PDF 重排演示文件。"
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
    output_paths = [output_dir / f"merge_{label}.pdf" for label in SAMPLE_PAGE_COUNTS]
    existing_paths = [
        path for path in output_paths if path.exists() or path.is_symlink()
    ]
    if existing_paths:
        existing_names = ", ".join(str(path) for path in existing_paths)
        parser.error(f"为避免覆盖文件，请先移除已有样例：{existing_names}")

    for label, output_path in zip(SAMPLE_PAGE_COUNTS, output_paths, strict=True):
        create_sample(output_path, label, SAMPLE_PAGE_COUNTS[label])

    print(f"已在 {output_dir} 生成两份合成 PDF（A：2 页，B：3 页）。")


if __name__ == "__main__":
    main()
