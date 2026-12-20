"""调整 PDF 页面顺序、方向并移除不需要的页面。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

__all__ = ["duplex_page_mapping", "organize_pages", "reassemble_duplex_pages"]


def duplex_page_mapping(
    front_page_count: int,
    back_page_count: int,
    reverse_back: bool = False,
    source_names: Sequence[str] | None = None,
) -> list[dict[str, int | str]]:
    """Return the output-page mapping for a duplex scan reassembly.

    Back pages are interleaved with front pages.  When ``reverse_back`` is
    true, the source back PDF is traversed from its last page to its first.
    """
    if type(front_page_count) is not int or type(back_page_count) is not int:
        raise ValueError("正面和背面 PDF 页数必须是整数。")
    if front_page_count < 1 or back_page_count < 1:
        raise ValueError("正面和背面 PDF 都必须至少包含一页。")
    if back_page_count not in (front_page_count, front_page_count - 1):
        raise ValueError(
            "正反面页数不匹配：背面页数须与正面相同，或比正面少 1 页。"
        )
    if type(reverse_back) is not bool:
        raise ValueError("背面页序设置无效。")
    names = _validate_source_names(source_names)

    mapping: list[dict[str, int | str]] = []
    for front_page in range(1, front_page_count + 1):
        front_entry: dict[str, int | str] = {
            "output_page": len(mapping) + 1,
            "side": "front",
            "source_page": front_page,
        }
        if names is not None:
            front_entry["source_file"] = names[0]
        mapping.append(front_entry)
        if front_page <= back_page_count:
            back_page = back_page_count - front_page + 1 if reverse_back else front_page
            back_entry: dict[str, int | str] = {
                "output_page": len(mapping) + 1,
                "side": "back",
                "source_page": back_page,
            }
            if names is not None:
                back_entry["source_file"] = names[1]
            mapping.append(back_entry)
    return mapping


def reassemble_duplex_pages(
    front_pdf: bytes,
    back_pdf: bytes,
    mapping: Sequence[Mapping[str, int | str]],
    source_names: Sequence[str] | None = None,
) -> bytes:
    """Reassemble duplex scans using a page mapping from ``duplex_page_mapping``."""
    names = _validate_source_names(source_names)
    readers: dict[str, PdfReader] = {}
    for side, data in (("front", front_pdf), ("back", back_pdf)):
        if not isinstance(data, bytes):
            raise ValueError(f"{side} PDF 数据格式无效。")
        try:
            reader = PdfReader(BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise ValueError("此 PDF 有密码保护，请先解除密码后再重试。")
            if not reader.pages:
                raise ValueError("PDF 中没有可处理的页面。")
            readers[side] = reader
        except ValueError as error:
            raise ValueError(f"{_side_name(side)} PDF：{error}") from error
        except Exception as error:
            raise ValueError(f"无法读取{_side_name(side)} PDF，请选择有效且未加密的文件。") from error

    if not isinstance(mapping, Sequence) or isinstance(mapping, (str, bytes, bytearray)):
        raise ValueError("页面映射格式无效。")

    front_page_count = len(readers["front"].pages)
    back_page_count = len(readers["back"].pages)
    expected_mappings = (
        duplex_page_mapping(front_page_count, back_page_count),
        duplex_page_mapping(front_page_count, back_page_count, reverse_back=True),
    )

    writer = PdfWriter()
    normalized_mapping: list[tuple[int, str, int]] = []
    source_file_count = 0
    for output_page, entry in enumerate(mapping, start=1):
        if not isinstance(entry, Mapping):
            raise ValueError("页面映射格式无效。")
        side = entry.get("side")
        source_page = entry.get("source_page")
        if "source_file" in entry:
            source_file_count += 1
        if (
            type(entry.get("output_page")) is not int
            or entry.get("output_page") != output_page
            or type(side) is not str
            or side not in readers
            or type(source_page) is not int
            or not 1 <= source_page <= len(readers[side].pages)
        ):
            raise ValueError("页面映射与源 PDF 页数不一致，请重新预览。")
        if names is not None and "source_file" in entry:
            source_file = entry["source_file"]
            expected_name = names[0] if side == "front" else names[1]
            if type(source_file) is not str or source_file != expected_name:
                raise ValueError("页面映射中的来源文件名与上传文件不一致，请重新预览。")
        normalized_mapping.append((output_page, side, source_page))

    if not mapping:
        raise ValueError("页面映射中没有可导出的页面。")
    if names is not None and source_file_count not in (0, len(mapping)):
        raise ValueError("页面映射格式无效。")
    if not any(
        normalized_mapping
        == [
            (entry["output_page"], entry["side"], entry["source_page"])
            for entry in expected_mapping
        ]
        for expected_mapping in expected_mappings
    ):
        raise ValueError("页面映射与源 PDF 页数不一致，请重新预览。")

    for _output_page, side, source_page in normalized_mapping:
        writer.add_page(readers[side].pages[source_page - 1])

    output = BytesIO()
    try:
        writer.write(output)
    except Exception as error:
        raise ValueError("无法生成重组后的 PDF，请检查源文件后重试。") from error
    return output.getvalue()


def _side_name(side: str) -> str:
    return "正面" if side == "front" else "背面"


def _validate_source_names(source_names: Sequence[str] | None) -> tuple[str, str] | None:
    if source_names is None:
        return None
    if isinstance(source_names, (str, bytes, bytearray)) or not isinstance(
        source_names, Sequence
    ) or len(source_names) != 2:
        raise ValueError("来源文件名格式无效。")
    if any(type(name) is not str or not name for name in source_names):
        raise ValueError("来源文件名格式无效。")
    return source_names[0], source_names[1]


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
