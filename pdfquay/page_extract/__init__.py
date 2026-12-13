"""按指定页码顺序提取 PDF 页面。"""

from contextlib import ExitStack
from io import BytesIO

from ..core import _copy_pages, _open_pdf, parse_page_ranges

__all__ = ["extract_pages"]


def extract_pages(pdf_bytes: bytes, pages: str) -> tuple[bytes, int]:
    """按从 1 开始的页码提取，保留顺序和重复项，返回新 PDF 字节及页数。"""
    if not isinstance(pdf_bytes, bytes):
        raise ValueError("PDF 数据格式无效。")

    with ExitStack() as stack:
        reader = _open_pdf(stack, pdf_bytes)
        indexes = parse_page_ranges(pages, len(reader.pages))
        output = BytesIO()
        _copy_pages(reader, indexes).write(output)
        return output.getvalue(), len(indexes)
