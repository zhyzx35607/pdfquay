"""Merge PDF documents supplied as bytes."""

from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError


def merge_pdfs(pdf_files: list[bytes]) -> bytes:
    """Merge two or more PDF byte strings and return the resulting PDF bytes."""
    if len(pdf_files) < 2:
        raise ValueError("合并至少需要两个 PDF 文件。")

    writer = PdfWriter()
    for pdf_bytes in pdf_files:
        if not isinstance(pdf_bytes, bytes):
            raise TypeError("PDF 输入必须是 bytes。")
        try:
            reader = PdfReader(BytesIO(pdf_bytes), strict=False)
            if reader.is_encrypted:
                raise ValueError("不支持加密 PDF。请先解除密码保护。")
            for page in reader.pages:
                writer.add_page(page)
        except ValueError:
            raise
        except (PyPdfError, EOFError, OSError) as error:
            raise ValueError("无法读取 PDF。文件可能已损坏或格式不受支持。") from error

    output = BytesIO()
    writer.write(output)
    return output.getvalue()
