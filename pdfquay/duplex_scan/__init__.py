"""交错合并双面扫描生成的正反面 PDF。"""

from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.errors import ParseError, PdfReadError

__all__ = ["count_pdf_pages", "interleave_page_pairs", "interleave_pdfs"]


def count_pdf_pages(data: bytes) -> int:
    """读取 PDF 字节并返回页面数。"""
    stream, reader = _open_pdf(data, "输入")
    try:
        return len(reader.pages)
    except (ParseError, PdfReadError, EOFError, OSError, ValueError) as error:
        raise ValueError("无法读取 PDF 页面，请检查文件是否有效或已损坏。") from error
    finally:
        stream.close()


def interleave_page_pairs(
    front_count: int, back_count: int, reverse_back: bool = False
) -> list[tuple[int, int | None]]:
    """返回 1-based 正反面页码配对；未配对的正面页以 ``None`` 表示。"""
    _validate_page_count(front_count, "正面")
    _validate_page_count(back_count, "背面")
    if type(reverse_back) is not bool:
        raise ValueError("reverse_back 必须是布尔值。")
    if front_count != back_count and front_count != back_count + 1:
        raise ValueError(
            f"正面 PDF 有 {front_count} 页、背面 PDF 有 {back_count} 页；"
            "仅支持两者页数相同，或正面恰好多 1 页。请检查扫描结果后重试。"
        )

    back_pages = (
        range(back_count, 0, -1) if reverse_back else range(1, back_count + 1)
    )
    back_page_numbers = iter(back_pages)
    return [
        (front_page, next(back_page_numbers, None))
        for front_page in range(1, front_count + 1)
    ]


def interleave_pdfs(
    front_pdf: bytes, back_pdf: bytes, reverse_back: bool = False
) -> bytes:
    """按正、反面交替合并两个 PDF，返回新的 PDF 字节。"""
    front_stream, front_reader = _open_pdf(front_pdf, "正面")
    try:
        back_stream, back_reader = _open_pdf(back_pdf, "背面")
        try:
            page_pairs = interleave_page_pairs(
                len(front_reader.pages), len(back_reader.pages), reverse_back
            )
            writer = PdfWriter()
            for front_page, back_page in page_pairs:
                writer.add_page(front_reader.pages[front_page - 1])
                if back_page is not None:
                    writer.add_page(back_reader.pages[back_page - 1])

            output = BytesIO()
            writer.write(output)
            return output.getvalue()
        except (ParseError, PdfReadError, EOFError, OSError, ValueError) as error:
            if isinstance(error, ValueError):
                raise
            raise ValueError("无法交错合并 PDF，请检查文件页面是否有效或已损坏。") from error
        finally:
            back_stream.close()
    finally:
        front_stream.close()


def _open_pdf(data: bytes, side: str) -> tuple[BytesIO, PdfReader]:
    if not isinstance(data, bytes):
        raise ValueError(f"{side} PDF 必须以 bytes 字节数据提供。")

    stream = BytesIO(data)
    try:
        reader = PdfReader(stream, strict=False)
    except (ParseError, PdfReadError, EOFError, OSError, TypeError, ValueError) as error:
        stream.close()
        raise ValueError(f"无法读取{side} PDF，请选择有效且未损坏的 PDF 文件。") from error
    if reader.is_encrypted:
        stream.close()
        raise ValueError(f"{side} PDF 已加密，请先解除密码保护后重试。")
    try:
        page_count = len(reader.pages)
    except (ParseError, PdfReadError, EOFError, OSError, TypeError, ValueError) as error:
        stream.close()
        raise ValueError(f"无法读取{side} PDF 页面，请检查文件是否有效或已损坏。") from error
    if page_count == 0:
        stream.close()
        raise ValueError(f"{side} PDF 至少需要包含一页。")
    return stream, reader


def _validate_page_count(page_count: int, side: str) -> None:
    if type(page_count) is not int or page_count < 0:
        raise ValueError(f"{side}页数必须是大于或等于 0 的整数。")
