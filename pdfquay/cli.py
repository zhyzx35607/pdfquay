"""pdfquay 命令行入口。"""

import argparse
import sys
from pathlib import Path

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

    duplex = commands.add_parser(
        "duplex", help="整理双面扫描的 PDF 页面", add_help=False
    )
    duplex.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    duplex.add_argument("fronts", type=Path, help="正面页 PDF 文件")
    duplex.add_argument("backs", type=Path, help="背面页 PDF 文件")
    duplex.add_argument(
        "--reverse-back", action="store_true", help="按相反顺序排列背面页"
    )
    duplex.add_argument(
        "-o", "--output", required=True, type=Path, help="输出文件（不会覆盖已有文件）"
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


def _duplex(args: argparse.Namespace) -> int:
    fronts = args.fronts
    backs = args.backs
    output = args.output
    try:
        if not fronts.is_file():
            raise ValueError(f"找不到正面页 PDF 文件：{fronts}")
        if not backs.is_file():
            raise ValueError(f"找不到背面页 PDF 文件：{backs}")
        if output.exists():
            raise ValueError(f"输出文件已存在，为保护原文件不会覆盖：{output}")
        resolved_output = output.resolve()
        if resolved_output in (fronts.resolve(), backs.resolve()):
            raise ValueError("输出文件不能与输入文件相同；请另选输出路径。")
        if not output.parent.is_dir():
            raise ValueError(f"输出目录不存在：{output.parent}")

        from .duplex_scan import interleave_pdfs

        result = interleave_pdfs(
            fronts.read_bytes(), backs.read_bytes(), reverse_back=args.reverse_back
        )
        with output.open("xb") as destination:
            destination.write(result)
    except (ValueError, OSError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"无法处理 PDF：{error}", file=sys.stderr)
        return 2

    print(f"已生成双面扫描整理文件：{output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "number-pages":
        return _number_pages(args)
    if args.command == "duplex":
        return _duplex(args)

    from .web import create_app

    create_app().run(host=args.host, port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
