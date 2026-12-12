"""调整 PDF 页面顺序、方向并移除不需要的页面。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

__all__ = ["organize_pages"]


def organize_pages(
    pdf_bytes: bytes,
    pages: Sequence[int],
    rotations: Mapping[int, int] | None = None,
) -> bytes:
    """按 1 起始的原页码顺序整理 PDF，并返回新的 PDF 字节。

    ``pages`` 中未出现的页面会被移除，重复页码无效。``rotations`` 以原页码
    为键，角度表示额外顺时针旋转量，支持 90 度的整数倍。旋转表中的页码也须
    出现在 ``pages`` 中。
    """
    if not isinstance(pdf_bytes, bytes):
        raise ValueError("PDF 数据格式无效。")
    try:
        reader = PdfReader(BytesIO(pdf_bytes), strict=False)
    except (PdfReadError, OSError, EOFError, ValueError) as error:
        raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error

    if reader.is_encrypted:
        raise ValueError("此 PDF 需要密码，请先解密后再整理页面。")
    page_count = len(reader.pages)
    if page_count < 1:
        raise ValueError("PDF 中没有可整理的页面。")

    order = _validate_page_order(pages, page_count)
    rotation_map = _validate_rotations(
        {} if rotations is None else rotations, page_count, set(order)
    )

    writer = PdfWriter()
    for page_number in order:
        page = writer.add_page(reader.pages[page_number - 1])
        angle = rotation_map.get(page_number, 0) % 360
        if angle:
            page.rotate(angle)

    output = BytesIO()
    try:
        writer.write(output)
    except (OSError, PdfReadError, ValueError) as error:
        raise ValueError("无法生成整理后的 PDF，请检查源文件后重试。") from error
    return output.getvalue()


def _validate_page_order(pages: Sequence[int], page_count: int) -> list[int]:
    if not isinstance(pages, Sequence) or isinstance(pages, (str, bytes, bytearray)):
        raise ValueError("页面顺序格式无效。")
    if not pages:
        raise ValueError("请至少保留一个页面。")

    order = list(pages)
    for page_number in order:
        if type(page_number) is not int or not 1 <= page_number <= page_count:
            raise ValueError(f"原页码必须在 1 到 {page_count} 之间。")
    if len(set(order)) != len(order):
        raise ValueError("页面顺序中不能重复指定原页码。")
    return order


def _validate_rotations(
    rotations: Mapping[int, int], page_count: int, included_pages: set[int]
) -> dict[int, int]:
    if not isinstance(rotations, Mapping):
        raise ValueError("旋转参数格式无效。")

    result: dict[int, int] = {}
    for page_number, angle in rotations.items():
        if type(page_number) is not int or not 1 <= page_number <= page_count:
            raise ValueError(f"旋转页码必须在 1 到 {page_count} 之间。")
        if page_number not in included_pages:
            raise ValueError(f"原页码 {page_number} 已从最终页面顺序中移除，不能旋转。")
        if type(angle) is not int or angle % 90 != 0:
            raise ValueError("旋转角度必须是 90 度的整数倍。")
        result[page_number] = angle % 360
    return result
