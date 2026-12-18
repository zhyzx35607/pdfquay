"""读取和写入 PDF 章节书签。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from io import BytesIO
from typing import Any

import pymupdf
from pypdf import PdfReader, PdfWriter

__all__ = ["read_outline", "write_outline"]


def read_outline(pdf_bytes: bytes) -> list[dict[str, Any]]:
    """读取 PDF 书签，返回标题、一级/二级层级和 1 起始的目标页码。

    PDF 书签层级超过两级时会折叠到二级；无法定位到页面的外部链接不属于
    章节导航，因此不会出现在编辑列表中。
    """
    with _open_pdf(pdf_bytes) as document:
        result: list[dict[str, Any]] = []
        toc = document.get_toc(simple=True)
        for row in toc:
            if len(row) < 3:
                continue
            level, title, page = row[:3]
            if not isinstance(title, str) or not title.strip():
                continue
            if type(page) is not int or page < 1:
                continue
            level = 1 if type(level) is not int or level <= 1 else 2
            if level == 2 and not any(item["level"] == 1 for item in result):
                level = 1
            result.append({"title": title, "page": page, "level": level})
        return result


def write_outline(
    pdf_bytes: bytes, outline: Sequence[Mapping[str, Any]]
) -> bytes:
    """将两级书签写入 PDF 并返回新文件字节，不修改输入内容。"""
    if not isinstance(outline, Sequence) or isinstance(outline, (str, bytes, bytearray)):
        raise ValueError("书签列表格式无效。")

    with _open_pdf(pdf_bytes) as document:
        if not outline:
            raise ValueError("目录不能为空，请至少添加一个章节书签。")

        entries: list[tuple[str, int, int]] = []
        has_level_one = False
        for index, item in enumerate(outline, start=1):
            if not isinstance(item, Mapping):
                raise ValueError(f"第 {index} 条书签格式无效。")
            title = item.get("title")
            page = item.get("page")
            level = item.get("level", 1)
            if not isinstance(title, str) or not title.strip():
                raise ValueError(f"第 {index} 条书签标题不能为空。")
            if type(page) is not int or not 1 <= page <= document.page_count:
                raise ValueError(f"第 {index} 条书签的目标页须在 1 到 {document.page_count} 之间。")
            if type(level) is not int or level not in (1, 2):
                raise ValueError(f"第 {index} 条书签只能设为一级或二级。")
            if level == 2 and not has_level_one:
                raise ValueError("二级书签前必须先有一级书签。")
            has_level_one = has_level_one or level == 1
            entries.append((title.strip(), page, level))

        try:
            reader = PdfReader(BytesIO(pdf_bytes))
            writer = PdfWriter(clone_from=reader)
            writer._root_object.pop("/Outlines", None)
            parent = None
            for title, page, level in entries:
                item_ref = writer.add_outline_item(title, page - 1, parent=parent if level == 2 else None)
                if level == 1:
                    parent = item_ref
            output = BytesIO()
            writer.write(output)
            return output.getvalue()
        except (RuntimeError, ValueError, TypeError, OSError) as error:
            raise ValueError("无法写入 PDF 书签，请检查文档后重试。") from error


def _open_pdf(pdf_bytes: bytes) -> pymupdf.Document:
    if not isinstance(pdf_bytes, bytes):
        raise ValueError("PDF 数据格式无效。")
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except (RuntimeError, ValueError, TypeError) as error:
        raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error
    if document.needs_pass:
        document.close()
        raise ValueError("此 PDF 需要密码，请先解密后再编辑书签。")
    if document.page_count < 1:
        document.close()
        raise ValueError("PDF 中没有可编辑的页面。")
    return document
