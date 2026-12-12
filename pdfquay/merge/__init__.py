"""按用户指定的文件顺序拼接 PDF 页面。"""

from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO

from pypdf import PdfReader, PdfWriter


def read_pdf(stream: BinaryIO, name: str | Path) -> PdfReader:
    try:
        reader = PdfReader(stream, strict=False)
        has_pages = not reader.is_encrypted and bool(reader.pages)
    except Exception as error:
        raise ValueError(f"无法读取 PDF：{name}。请检查文件是否完整。") from error
    if reader.is_encrypted:
        raise ValueError(f"不支持加密 PDF：{name}。请先解除密码保护。")
    if not has_pages:
        raise ValueError(f"PDF 中没有可处理的页面：{name}。")
    return reader


def merge_streams(files: Iterable[tuple[str | Path, BinaryIO]]) -> PdfWriter:
    writer = PdfWriter()
    for name, stream in files:
        reader = read_pdf(stream, name)
        try:
            for page in reader.pages:
                writer.add_page(page)
        except Exception as error:
            raise ValueError(f"无法合并 PDF：{name}。请检查文件是否完整。") from error
    return writer
