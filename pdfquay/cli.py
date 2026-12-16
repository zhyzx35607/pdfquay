"""pdfquay 命令行入口。"""

import argparse
import sys
from pathlib import Path

from .core import extract_pages_bytes, parse_page_ranges, pdf_page_count
from .page_numbers import NumberingOptions, number_pages


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdfquay", description="在本机整理 PDF 文件。", add_help=False
    )
    parser.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    commands = parser.add_subparsers(dest="command", required=True)

    numbering = commands.add_parser(
        "number-pages", help="为 PDF 页面添加页码", add_help=False
    )
    numbering.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    numbering.add_argument("input", type=Path, help="原始 PDF 文件")
    numbering.add_argument("-o", "--output", required=True, type=Path, help="输出文件（不会覆盖已有文件）")
    numbering.add_argument("--position", choices=("left", "center", "right"), default="center", help="页脚位置（默认：center）")
    numbering.add_argument("--format", choices=("number", "fraction"), default="number", help="数字格式：页码，或当前页/总页数（默认：number）")
    numbering.add_argument("--start", type=int, default=1, help="跳过封面后的起始编号（默认：1）")
    numbering.add_argument("--skip", type=int, default=0, help="跳过开头页数，不添加页码（默认：0）")

    organizer = commands.add_parser(
        "organize", help="调整 PDF 页面顺序、旋转或移除页面", add_help=False
    )
    organizer.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    organizer.add_argument("input", type=Path, help="原始 PDF 文件")
    organizer.add_argument(
        "-o", "--output", required=True, type=Path,
        help="整理后的新 PDF 文件（必须是尚不存在的路径）",
    )
    organizer.add_argument(
        "--order", required=True, metavar="页码列表",
        help="输出顺序，使用逗号分隔的原页码，例如 3,1,4；未列出的页面将移除",
    )
    organizer.add_argument(
        "--rotate", action="append", default=[], metavar="页码:角度",
        help="按原页码顺时针旋转 90、180 或 270 度，可重复此参数或用逗号分隔",
    )

    extraction = commands.add_parser(
        "extract-pages", help="按页码范围抽取页面到一个新 PDF", add_help=False
    )
    extraction.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    extraction.add_argument("input", type=Path, help="原始 PDF 文件")
    extraction.add_argument(
        "--pages", required=True, metavar="页码范围",
        help="要抽取的页码，使用逗号分隔单页或连续范围，例如 2-4,7,10-12",
    )
    extraction.add_argument(
        "-o", "--output", required=True, type=Path,
        help="抽取后的新 PDF 文件（不会覆盖已有文件）",
    )

    server = commands.add_parser("serve", help="启动本机网页工具", add_help=False)
    server.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    server.add_argument("--host", default="127.0.0.1", help="监听地址（默认：127.0.0.1）")
    server.add_argument("--port", type=int, default=8000, help="监听端口（默认：8000）")
    return parser


def _number_pages(args: argparse.Namespace) -> int:
    source = args.input
    output = args.output
    try:
        if not source.is_file():
            raise ValueError(f"找不到输入文件：{source}")
        if output.exists():
            raise ValueError(f"输出文件已存在，为保护原文件不会覆盖：{output}")
        if source.resolve() == output.resolve():
            raise ValueError("输入文件与输出文件相同；请另选输出路径。")
        if not output.parent.is_dir():
            raise ValueError(f"输出目录不存在：{output.parent}")

        options = NumberingOptions(
            position=args.position,
            number_format=args.format,
            start=args.start,
            skip=args.skip,
        )
        result = number_pages(source.read_bytes(), options)
        output.write_bytes(result)
    except (ValueError, OSError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"无法处理 PDF：{error}", file=sys.stderr)
        return 2

    print(f"已保存带页码的文件：{output}")
    return 0


def _parse_page_order(value: str) -> list[int]:
    pages: list[int] = []
    for item in value.split(","):
        item = item.strip()
        if not item or not item.isdecimal():
            raise ValueError(f"无效的输出页码：{item!r}。请使用逗号分隔的正整数，例如 3,1,4。")
        page = int(item)
        if page < 1:
            raise ValueError("页码必须从 1 开始。")
        if page in pages:
            raise ValueError(f"输出顺序中重复指定了第 {page} 页。")
        pages.append(page)
    if not pages:
        raise ValueError("请至少指定一个输出页面。")
    return pages


def _parse_rotations(values: list[str]) -> dict[int, int]:
    rotations: dict[int, int] = {}
    for value in values:
        for item in value.split(","):
            item = item.strip()
            parts = item.split(":")
            if len(parts) != 2 or not parts[0].isdecimal() or not parts[1].isdecimal():
                raise ValueError(
                    f"无效的旋转参数：{item!r}。请使用“原页码:角度”，例如 4:90。"
                )
            page, angle = map(int, parts)
            if page < 1:
                raise ValueError("旋转页码必须从 1 开始。")
            if angle not in (90, 180, 270):
                raise ValueError("旋转角度仅支持 90、180 或 270 度。")
            if page in rotations:
                raise ValueError(f"旋转参数中重复指定了第 {page} 页。")
            rotations[page] = angle
    return rotations


def _organize(args: argparse.Namespace) -> int:
    source = args.input
    output = args.output
    try:
        if not source.is_file():
            raise ValueError(f"找不到输入文件：{source}")
        if output.exists():
            raise ValueError(f"输出文件已存在，为保护原文件不会覆盖：{output}")
        if source.resolve() == output.resolve():
            raise ValueError("输入文件与输出文件相同；请另选输出路径。")
        if not output.parent.is_dir():
            raise ValueError(f"输出目录不存在：{output.parent}")

        pages = _parse_page_order(args.order)
        rotations = _parse_rotations(args.rotate)
        from .page_organizer import organize_pages

        result = organize_pages(source.read_bytes(), pages, rotations)
        # 以独占方式创建，避免检查路径后被其他进程抢先创建而覆盖文件。
        created = False
        try:
            with output.open("xb") as stream:
                created = True
                stream.write(result)
        except Exception:
            if created:
                output.unlink(missing_ok=True)
            raise
    except (ValueError, OSError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"无法整理 PDF：{error}", file=sys.stderr)
        return 2

    print(f"已保存整理后的 PDF：{output}")
    return 0


def _extract_pages(args: argparse.Namespace) -> int:
    source = args.input
    output = args.output
    try:
        if not source.is_file():
            raise ValueError(f"找不到输入文件：{source}")
        if source.resolve() == output.resolve():
            raise ValueError("输入文件与输出文件相同；请另选输出路径。")
        if output.exists():
            raise ValueError(f"输出文件已存在，为保护原文件不会覆盖：{output}")
        if not output.parent.is_dir():
            raise ValueError(f"输出目录不存在：{output.parent}")

        pages = parse_page_ranges(args.pages, pdf_page_count(source))
        result = extract_pages_bytes(source.read_bytes(), pages)
        # 以独占方式创建，避免检查路径后被其他进程抢先创建而覆盖文件。
        created = False
        try:
            with output.open("xb") as stream:
                created = True
                stream.write(result)
        except Exception:
            if created:
                output.unlink(missing_ok=True)
            raise
    except (ValueError, OSError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"无法抽取 PDF 页面：{error}", file=sys.stderr)
        return 2

    print(f"已保存抽取后的 PDF：{output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "number-pages":
        return _number_pages(args)
    if args.command == "organize":
        return _organize(args)
    if args.command == "extract-pages":
        return _extract_pages(args)

    from .web import create_app

    create_app().run(host=args.host, port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
