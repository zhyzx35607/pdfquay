"""pdfquay 命令行入口。"""

import argparse
import sys
from pathlib import Path

from .page_numbers import NumberingOptions, number_pages
from .pdf_merge import merge_pdfs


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

    merging = commands.add_parser("merge", help="合并多个 PDF 文件", add_help=False)
    merging.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    merging.add_argument("inputs", nargs="+", type=Path, help="PDF 文件或目录；目录按文件名排序")
    merging.add_argument("-o", "--output", required=True, type=Path, help="输出文件（不会覆盖已有文件）")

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


def _merge_inputs(inputs: list[Path]) -> list[Path]:
    pdf_paths = []
    for source in inputs:
        if source.is_dir():
            directory_pdfs = sorted(
                (
                    path
                    for path in source.iterdir()
                    if path.is_file() and path.suffix.lower() == ".pdf"
                ),
                key=lambda path: (path.name.casefold(), path.name),
            )
            if not directory_pdfs:
                raise ValueError(f"目录中没有 PDF 文件：{source}")
            pdf_paths.extend(directory_pdfs)
        elif source.is_file():
            pdf_paths.append(source)
        else:
            raise ValueError(f"找不到输入文件或目录：{source}")

    if len(pdf_paths) < 2:
        raise ValueError("合并至少需要两个 PDF 文件。")
    return pdf_paths


def _merge(args: argparse.Namespace) -> int:
    output = args.output
    try:
        if output.exists():
            raise ValueError(f"输出文件已存在，为保护原文件不会覆盖：{output}")
        if not output.parent.is_dir():
            raise ValueError(f"输出目录不存在：{output.parent}")

        inputs = _merge_inputs(args.inputs)
        result = merge_pdfs([path.read_bytes() for path in inputs])
        with output.open("xb") as stream:
            stream.write(result)
    except (ValueError, OSError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"无法合并 PDF：{error}", file=sys.stderr)
        return 2

    print(f"已保存合并后的文件：{output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "number-pages":
        return _number_pages(args)
    if args.command == "merge":
        return _merge(args)

    from .web import create_app

    create_app().run(host=args.host, port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
