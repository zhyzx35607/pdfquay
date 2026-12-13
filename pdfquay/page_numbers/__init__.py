"""在 PDF 页脚叠加页码，并使用同一份结果生成预览。"""

from dataclasses import dataclass

import pymupdf

__all__ = ["NumberingOptions", "number_pages", "preview_page"]


@dataclass(frozen=True)
class NumberingOptions:
    """页码位置、格式、起始编号和跳过的封面页数。"""

    position: str = "center"
    number_format: str = "number"
    start: int = 1
    skip: int = 0

    def __post_init__(self) -> None:
        if self.position not in {"left", "center", "right"}:
            raise ValueError("页码位置必须为 left、center 或 right。")
        if self.number_format not in {"number", "fraction"}:
            raise ValueError("页码格式必须为 number 或 fraction。")
        if type(self.start) is not int or self.start < 0:
            raise ValueError("起始编号必须是大于或等于 0 的整数。")
        if type(self.skip) is not int or self.skip < 0:
            raise ValueError("跳过的封面页数必须是大于或等于 0 的整数。")


def _open_pdf(pdf_bytes: bytes) -> pymupdf.Document:
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except (RuntimeError, ValueError, TypeError) as exc:
        raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from exc
    if document.needs_pass:
        document.close()
        raise ValueError("此 PDF 需要密码，请先解密后再添加页码。")
    if not document.page_count:
        document.close()
        raise ValueError("PDF 中没有可编号的页面。")
    return document


def number_pages(
    pdf_bytes: bytes, options: NumberingOptions | None = None
) -> bytes:
    """返回新的 PDF 字节；输入文件和已有正文保持不变。

    跳过页之后从 start 开始递增。fraction 格式的分母为原文件总页数，
    包含跳过的封面。位置以阅读器显示的页面方向为准。
    """
    options = options or NumberingOptions()
    with _open_pdf(pdf_bytes) as document:
        if options.skip > document.page_count:
            raise ValueError("跳过的封面页数不能超过 PDF 总页数。")
        for index in range(options.skip, document.page_count):
            page = document[index]
            label = str(options.start + index - options.skip)
            if options.number_format == "fraction":
                label += f"/{document.page_count}"

            width, height = page.rect.width, page.rect.height
            margin = min(24, width / 10)
            font_size = min(11, height / 8)
            text_width = pymupdf.get_text_length(label, fontsize=font_size)
            if text_width > width - 2 * margin:
                font_size *= (width - 2 * margin) / text_width
                text_width = width - 2 * margin
            x = {
                "left": margin,
                "center": (width - text_width) / 2,
                "right": width - margin - text_width,
            }[options.position]
            baseline = pymupdf.Point(x, height - min(18, height / 10))
            page.insert_text(
                baseline * page.derotation_matrix,
                label,
                fontsize=font_size,
                fontname="helv",
                color=(0, 0, 0),
                rotate=page.rotation,
                overlay=True,
            )
        return document.tobytes(deflate=True)


def preview_page(
    pdf_bytes: bytes,
    options: NumberingOptions | None = None,
    page_index: int = 0,
    max_width: int = 1000,
    *,
    original: bool = False,
) -> bytes:
    """渲染原文或已编号结果中的指定页面，返回 PNG；页索引从 0 开始。"""
    if type(max_width) is not int or max_width < 1:
        raise ValueError("预览宽度必须是正整数。")
    if not original:
        pdf_bytes = number_pages(pdf_bytes, options)
    with _open_pdf(pdf_bytes) as document:
        if type(page_index) is not int or not 0 <= page_index < document.page_count:
            raise ValueError("预览页超出 PDF 页面范围。")
        page = document[page_index]
        scale = max_width / page.rect.width
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes(
            "png"
        )
