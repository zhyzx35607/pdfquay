"""pdfquay 命令行入口。"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from pdfquay import __version__
from pdfquay.core import (
    create_demo_pdf,
    extract_pages,
    merge_pdfs,
    parse_page_ranges,
    pdf_page_count,
    rotate_pdf,
    split_pdf,
)
from pdfquay.web import serve


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdfquay",
        description="在本机合并、拆分、提取和旋转 PDF 页面。",
    )
    parser.add_argument("--version", action="version", version=f"pdfquay {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    merge = commands.add_parser("merge", help="按给定顺序合并多个 PDF")
    merge.add_argument("inputs", nargs="+", type=Path, metavar="PDF")
    merge.add_argument("-o", "--output", required=True, type=Path, help="输出 PDF 路径")

    extract = commands.add_parser("extract", help="按页码和给定顺序提取页面")
    extract.add_argument("input", type=Path, metavar="PDF")
    extract.add_argument("-o", "--output", required=True, type=Path, help="输出 PDF 路径")
    extract.add_argument("--pages", required=True, help="页码表达式，例如 3,1,5-6")

    split = commands.add_parser("split", help="按页码范围拆分为多个 PDF")
    split.add_argument("input", type=Path, metavar="PDF")
    split.add_argument("-o", "--output-dir", required=True, type=Path, help="输出目录")
    split.add_argument("--ranges", required=True, help="拆分范围，例如 1-2,3-5")

    rotate = commands.add_parser("rotate", help="旋转指定页面")
    rotate.add_argument("input", type=Path, metavar="PDF")
    rotate.add_argument("-o", "--output", required=True, type=Path, help="输出 PDF 路径")
    rotate.add_argument("--pages", required=True, help="页码表达式，例如 1,3-4")
    rotate.add_argument(
        "--angle", required=True, type=int, choices=(90, 180, 270), help="顺时针角度"
    )

    server = commands.add_parser("serve", help="启动本机网页工作台")
    server.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    server.add_argument("--port", type=int, default=8765, help="监听端口，默认 8765")

    demo = commands.add_parser("demo", help="生成包含三页文字标记的演示 PDF")
    demo.add_argument("-o", "--output", required=True, type=Path, help="演示 PDF 路径")
    return parser


def _run(args: argparse.Namespace) -> None:
    if args.command == "merge":
        merge_pdfs(args.inputs, args.output)
        print(f"已合并 {len(args.inputs)} 个文件：{args.output}")
    elif args.command == "extract":
        page_count = pdf_page_count(args.input)
        pages = parse_page_ranges(args.pages, page_count)
        extract_pages(args.input, args.output, pages)
        print(f"已提取 {len(pages)} 页：{args.output}")
    elif args.command == "split":
        page_count = pdf_page_count(args.input)
        ranges = [parse_page_ranges(part.strip(), page_count) for part in args.ranges.split(",")]
        outputs = split_pdf(args.input, args.output_dir, ranges)
        for output in outputs:
            print(output)
    elif args.command == "rotate":
        page_count = pdf_page_count(args.input)
        pages = parse_page_ranges(args.pages, page_count)
        rotate_pdf(args.input, args.output, pages, args.angle)
        print(f"已旋转 {len(pages)} 页 {args.angle}°：{args.output}")
    elif args.command == "serve":
        serve(args.host, args.port)
    elif args.command == "demo":
        create_demo_pdf(args.output)
        print(f"已生成三页演示 PDF：{args.output}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (OSError, ValueError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 1
    return 0
