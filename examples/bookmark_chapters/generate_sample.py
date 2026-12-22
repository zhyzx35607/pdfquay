#!/usr/bin/env python3
"""生成用于检查按书签拆分章节的合成 PDF。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


PAGE_COUNT = 12
PAGE_WIDTH = 612
PAGE_HEIGHT = 792
BOOKMARKS = [
    [1, "第一章 绪论", 3],
    [2, "1.1 研究背景", 4],
    [1, "第二章 方法", 7],
    [2, "2.1 数据准备", 8],
    [1, "第三章 结论", 9],
    [2, "3.1 后续工作", 11],
]


def create_sample(output_path: Path) -> None:
    with pymupdf.open() as document:
        for page_number in range(1, PAGE_COUNT + 1):
            page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            page.insert_textbox(
                pymupdf.Rect(40, 40, PAGE_WIDTH - 40, 76),
                "脱敏演示样例 · 不含真实数据",
                fontname="china-s",
                fontsize=16,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.10, 0.28, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(48, 300, PAGE_WIDTH - 48, 390),
                f"PDFQUAY-BOOKMARK-CHAPTER-PAGE-{page_number:02d}",
                fontname="helv",
                fontsize=23,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.10, 0.28, 0.52),
            )
            page.insert_textbox(
                pymupdf.Rect(48, 680, PAGE_WIDTH - 48, 710),
                f"合成演示样例 · 物理页码 {page_number}",
                fontname="helv",
                fontsize=12,
                align=pymupdf.TEXT_ALIGN_CENTER,
                color=(0.3, 0.3, 0.3),
            )

        document.set_toc(BOOKMARKS)
        document.save(output_path, garbage=4, deflate=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="在指定的仓库外路径生成章节书签拆分演示 PDF。"
    )
    parser.add_argument(
        "output_path",
        type=Path,
        metavar="输出 PDF",
        help="保存生成 PDF 的仓库外路径",
    )
    arguments = parser.parse_args()
    output_path = arguments.output_path.resolve()
    repository_root = Path(__file__).resolve().parents[2]
    if output_path == repository_root or repository_root in output_path.parents:
        parser.error("输出文件必须位于仓库目录之外。")
    if output_path.exists():
        parser.error(f"为避免覆盖已有文件，请先移除：{output_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    create_sample(output_path)
    print(f"已生成 12 页章节拆分样例：{output_path}")


if __name__ == "__main__":
    main()
