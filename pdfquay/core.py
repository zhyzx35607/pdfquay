"""PDF page operations used by the command-line and web interfaces."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from contextlib import ExitStack
from io import BytesIO
from math import isfinite
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.errors import PdfReadError
from pypdf.generic import NameObject, RectangleObject

_PAGE_RANGE = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")
_ROTATIONS = {90, 180, 270}
_WRITABLE_METADATA_KEYS = {
    "Title",
    "Author",
    "Subject",
    "Keywords",
    "Creator",
    "Producer",
    "CreationDate",
    "ModDate",
    "Trapped",
}


def read_metadata_bytes(data: bytes) -> dict[str, str]:
    """Return PDF document information with slash-free field names."""
    reader = _open_pdf_bytes(data)
    try:
        metadata = reader.metadata
        if metadata is None:
            return {}
        return {
            str(key).removeprefix("/"): (
                str(value)[1:]
                if isinstance(value, NameObject) and str(value).startswith("/")
                else str(value)
            )
            for key, value in metadata.items()
            if value is not None
        }
    except Exception as error:
        raise ValueError("无法读取 PDF 元数据，请检查文件后重试。") from error


def edit_metadata_bytes(data: bytes, updates: dict[str, str]) -> bytes:
    """Update selected PDF document information fields, preserving all pages."""
    reader = _open_pdf_bytes(data)
    if not isinstance(updates, Mapping):
        raise ValueError("元数据更新格式无效。")

    normalized: dict[str, str] = {}
    for key, value in updates.items():
        field = key.removeprefix("/") if isinstance(key, str) else key
        if not isinstance(field, str) or field not in _WRITABLE_METADATA_KEYS:
            raise ValueError(f"不支持的元数据字段：{key}。")
        if not isinstance(value, str):
            raise ValueError("元数据值必须是字符串。")
        if not value.strip():
            raise ValueError("元数据值不能为空。")
        if field == "Trapped":
            trapped_value = value.strip().removeprefix("/")
            if trapped_value not in {"True", "False", "Unknown"}:
                raise ValueError("陷印状态必须为 True、False 或 Unknown。")
            normalized[field] = trapped_value
        else:
            normalized[field] = value

    writer = PdfWriter()
    output = BytesIO()
    try:
        writer.clone_document_from_reader(reader)
        writer.add_metadata({f"/{key}": value for key, value in normalized.items()})
        if "Trapped" in normalized:
            writer._info.get_object()[NameObject("/Trapped")] = NameObject(
                f"/{normalized['Trapped'].lstrip('/')}"
            )
        writer.write(output)
    except Exception as error:
        raise ValueError("无法保存 PDF 元数据，请检查文件后重试。") from error
    return output.getvalue()


def parse_page_ranges(spec: str, page_count: int) -> list[int]:
    """Parse 1-based page numbers and inclusive ranges into 0-based indexes.

    Comma-separated pieces retain their written order, so ``"3,1-2"``
    selects the third page followed by the first and second pages.
    """
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("请至少指定一个页码或页码范围。")
    if page_count < 1:
        raise ValueError("PDF 中没有可处理的页面。")

    pages: list[int] = []
    for piece in spec.split(","):
        piece = piece.strip()
        match = _PAGE_RANGE.fullmatch(piece)
        if not match:
            raise ValueError(f"无效的页码范围：{piece!r}。请使用 1、2-4 这样的格式。")

        try:
            first = int(match.group(1))
            last = int(match.group(2) or first)
        except ValueError as error:
            raise ValueError(
                "页码数字过长或格式无效，请使用有效的页码或页码范围。"
            ) from error
        if first < 1 or last < 1:
            raise ValueError("页码必须从 1 开始。")
        if first > last:
            raise ValueError(f"页码范围不能倒序：{piece!r}。")
        if last > page_count:
            raise ValueError(f"页码 {last} 超出 PDF 的总页数 {page_count}。")
        pages.extend(range(first - 1, last))

    return pages


def batch_split_ranges(page_count: int, pages_per_file: int) -> list[tuple[int, int]]:
    """Return 1-based inclusive page ranges for fixed-count PDF batches."""
    if type(page_count) is not int or page_count < 1:
        raise ValueError("PDF 页数必须是正整数。")
    if type(pages_per_file) is not int or pages_per_file < 1:
        raise ValueError("每个拆分文件的页数必须是正整数。")

    return [
        (start, min(start + pages_per_file - 1, page_count))
        for start in range(1, page_count + 1, pages_per_file)
    ]


def split_batches_bytes(
    source: bytes, pages_per_file: int
) -> list[tuple[tuple[int, int], bytes]]:
    """Split a PDF into sequential fixed-count batches and return their ranges."""
    if type(pages_per_file) is not int or pages_per_file < 1:
        raise ValueError("每卷页数必须是大于或等于 1 的正整数。")

    page_count = pdf_page_count_bytes(source)
    ranges = batch_split_ranges(page_count, pages_per_file)
    page_groups = [range(start - 1, end) for start, end in ranges]
    pdfs = split_pages_bytes(source, page_groups)
    return list(zip(ranges, pdfs, strict=True))


def pdf_page_count(source: str | Path) -> int:
    """Read and validate a PDF before returning its number of pages."""
    with ExitStack() as stack:
        return len(_open_pdf(stack, Path(source)).pages)


def merge_pdfs(inputs: Sequence[str | Path], output: str | Path) -> Path:
    """Merge PDFs in the supplied order and write the result to ``output``."""
    paths = [Path(source) for source in inputs]
    if not paths:
        raise ValueError("合并至少需要一个 PDF 文件。")
    destination = Path(output)
    _ensure_output_is_not_input(destination, paths)

    writer = PdfWriter()
    with ExitStack() as stack:
        for source in paths:
            try:
                reader = _open_pdf(stack, source)
                for page in reader.pages:
                    writer.add_page(page)
            except ValueError:
                raise
            except Exception as error:
                raise ValueError(
                    f"无法读取 PDF：{source}。文件可能已损坏或格式不受支持。"
                ) from error
        _write_pdf(writer, destination)
    return destination


def merge_pdfs_bytes(
    inputs: Sequence[bytes],
    names: Sequence[str] | None = None,
    order: Sequence[Mapping[str, int]] | None = None,
) -> bytes:
    """Merge uploaded PDF bytes and return an independent PDF.

    ``names`` is used only to make validation errors identify the upload that
    caused them. ``order`` optionally maps every output page to a 0-based file
    index and 1-based source page. The source byte strings are never modified.
    """
    sources = list(inputs)
    if len(sources) < 2:
        raise ValueError("合并至少需要两个 PDF 文件。")

    labels = (
        list(names)
        if names is not None
        else [f"第 {index} 个文件" for index in range(1, len(sources) + 1)]
    )
    if len(labels) != len(sources):
        raise ValueError("合并文件名称与文件数量不一致。")

    readers: list[PdfReader] = []
    current_label = labels[0]
    try:
        for source, label in zip(sources, labels, strict=True):
            current_label = label
            try:
                readers.append(_open_pdf_bytes(source))
            except ValueError as error:
                raise ValueError(f"文件“{label}”：{error}") from error
            except Exception as error:
                raise ValueError(
                    f"文件“{label}”：无法读取 PDF。文件可能已损坏或格式不受支持。"
                ) from error

        page_references: list[tuple[int, int]] | None = None
        if order is not None:
            page_references = _validate_merge_order(order, readers)

        writer = PdfWriter()
        if page_references is None:
            for reader in readers:
                for page in reader.pages:
                    writer.add_page(page)
        else:
            for file_index, page_number in page_references:
                writer.add_page(readers[file_index].pages[page_number - 1])

        output = BytesIO()
        try:
            writer.write(output)
        except (OSError, PdfReadError, EOFError, ValueError) as error:
            raise ValueError("无法生成合并后的 PDF，请检查文件并重试。") from error
        return output.getvalue()
    except ValueError:
        raise
    except Exception as error:
        raise ValueError(
            f"文件“{current_label}”：无法生成合并后的 PDF，请检查文件并重试。"
        ) from error


def _validate_merge_order(
    order: Sequence[Mapping[str, int]], readers: Sequence[PdfReader]
) -> list[tuple[int, int]]:
    if not isinstance(order, Sequence) or isinstance(order, (str, bytes, bytearray)):
        raise ValueError("页面顺序格式无效，请提供页面映射数组。")

    total_pages = sum(len(reader.pages) for reader in readers)
    if len(order) != total_pages:
        raise ValueError("页面顺序必须包含所有源 PDF 页面，且每页恰好一次。")

    references: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for entry in order:
        if (
            not isinstance(entry, Mapping)
            or set(entry) != {"file_index", "page"}
            or type(entry["file_index"]) is not int
            or type(entry["page"]) is not int
        ):
            raise ValueError("页面顺序格式无效，每项须包含整数 file_index 和 page。")

        file_index = entry["file_index"]
        page_number = entry["page"]
        if (
            not 0 <= file_index < len(readers)
            or not 1 <= page_number <= len(readers[file_index].pages)
        ):
            raise ValueError("页面顺序包含超出源 PDF 范围的页面引用。")

        reference = (file_index, page_number)
        if reference in seen:
            raise ValueError("页面顺序包含重复页面；每个源页面必须恰好一次。")
        seen.add(reference)
        references.append(reference)

    if len(seen) != total_pages:
        raise ValueError("页面顺序必须包含所有源 PDF 页面，且每页恰好一次。")
    return references


def extract_pages(
    source: str | Path, output: str | Path, pages: Sequence[int]
) -> Path:
    """Extract 0-based page indexes in the requested order."""
    source_path = Path(source)
    destination = Path(output)
    _ensure_output_is_not_input(destination, [source_path])

    writer = PdfWriter()
    with ExitStack() as stack:
        reader = _open_pdf(stack, source_path)
        indexes = _validate_indexes(pages, len(reader.pages))
        for index in indexes:
            writer.add_page(reader.pages[index])
        _write_pdf(writer, destination)
    return destination


def extract_pages_bytes(source: bytes, pages: Sequence[int]) -> bytes:
    """Extract 0-based indexes into one PDF, preserving order and duplicates."""
    reader = _open_pdf_bytes(source)
    page_count = len(reader.pages)

    indexes = _validate_indexes(pages, page_count)
    writer = PdfWriter()
    output = BytesIO()
    try:
        for index in indexes:
            writer.add_page(reader.pages[index])
        writer.write(output)
    except (OSError, PdfReadError, EOFError, ValueError) as error:
        raise ValueError("无法生成抽取后的 PDF，请检查源文件后重试。") from error
    return output.getvalue()


def split_pages_bytes(
    source: bytes, ranges: Sequence[Sequence[int]]
) -> list[bytes]:
    """Split 0-based page-index groups into separate PDFs in memory."""
    if not ranges:
        raise ValueError("拆分至少需要指定一个页码范围。")

    reader = _open_pdf_bytes(source)
    page_count = len(reader.pages)
    results: list[bytes] = []
    for page_indexes in ranges:
        indexes = _validate_indexes(page_indexes, page_count)
        writer = PdfWriter()
        output = BytesIO()
        try:
            for index in indexes:
                writer.add_page(reader.pages[index])
            writer.write(output)
        except (OSError, PdfReadError, EOFError, ValueError) as error:
            raise ValueError("无法生成拆分后的 PDF，请检查源文件后重试。") from error
        results.append(output.getvalue())
    return results


def bookmark_chapter_items_bytes(source: bytes) -> list[dict[str, Any]]:
    """Return chapter page ranges from the PDF's level-one bookmarks.

    Page numbers in each item are 1-based and inclusive, while ``page_indexes``
    contains 0-based indexes suitable for :func:`split_pages_bytes`.
    """
    reader = _open_pdf_bytes(source)
    page_count = len(reader.pages)
    try:
        outline = reader.outline
    except Exception as error:
        raise ValueError("无法读取 PDF 一级书签，请检查文件后重试。") from error

    destinations = [item for item in outline if not isinstance(item, list)]
    if not destinations:
        raise ValueError("PDF 中没有一级书签，无法按章节拆分。")

    chapters: list[tuple[list[str], int]] = []
    previous_title: str | None = None
    previous_page: int | None = None
    for number, destination in enumerate(destinations, start=1):
        title = getattr(destination, "title", None)
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"第 {number} 个一级书签标题无效。")
        try:
            page_index = reader.get_destination_page_number(destination)
        except Exception as error:
            raise ValueError(
                f"第 {number} 个一级书签“{title}”的目标页无法解析。"
            ) from error
        if (
            isinstance(page_index, bool)
            or not isinstance(page_index, int)
            or page_index < 0
            or page_index >= page_count
        ):
            raise ValueError(
                f"第 {number} 个一级书签“{title}”的目标页无法解析或超出 PDF 页数范围。"
            )
        if previous_page is not None and page_index < previous_page:
            raise ValueError(
                f"第 {number} 个一级书签“{title}”的目标页（第 {page_index + 1} 页）"
                f"早于前一书签“{previous_title}”的目标页（第 {previous_page + 1} 页），"
                "一级书签不能倒序。请按实际 PDF 页序调整书签后重试。"
            )
        if chapters and page_index == chapters[-1][1]:
            chapters[-1][0].append(title)
        else:
            chapters.append(([title], page_index))
        previous_title = title
        previous_page = page_index

    items: list[dict[str, Any]] = []
    first_chapter_index = chapters[0][1]
    if first_chapter_index > 0:
        items.append(
            {
                "id": "preface",
                "title": "前置内容",
                "start_page": 1,
                "end_page": first_chapter_index,
                "page_count": first_chapter_index,
                "page_indexes": list(range(first_chapter_index)),
            }
        )

    for number, (titles, start_index) in enumerate(chapters, start=1):
        end_index = (
            chapters[number][1] - 1
            if number < len(chapters)
            else page_count - 1
        )
        items.append(
            {
                "id": f"chapter-{number}",
                "title": "、".join(titles),
                "start_page": start_index + 1,
                "end_page": end_index + 1,
                "page_count": end_index - start_index + 1,
                "page_indexes": list(range(start_index, end_index + 1)),
            }
        )
    return items


def pdf_page_count_bytes(source: bytes) -> int:
    """Read and validate an uploaded PDF before returning its number of pages."""
    return len(_open_pdf_bytes(source).pages)


def fit_pages_to_a4_bytes(source: bytes, orientation: str = "portrait") -> bytes:
    """Fit each visible page area onto a centered A4 page without rasterizing."""
    if orientation not in ("portrait", "landscape"):
        raise ValueError("页面方向必须是 portrait 或 landscape。")

    reader = _open_pdf_bytes(source)
    a4_width, a4_height = 210 * 72 / 25.4, 297 * 72 / 25.4
    if orientation == "landscape":
        a4_width, a4_height = a4_height, a4_width

    writer = PdfWriter()
    output = BytesIO()
    try:
        for source_page in reader.pages:
            page = source_page
            page[NameObject("/MediaBox")] = RectangleObject(page.mediabox)
            page[NameObject("/CropBox")] = RectangleObject(page.cropbox)
            page.transfer_rotation_to_content()

            crop_box = page.cropbox
            crop_left = float(crop_box.left)
            crop_bottom = float(crop_box.bottom)
            crop_width = float(crop_box.width)
            crop_height = float(crop_box.height)
            if (
                not all(
                    isfinite(value)
                    for value in (crop_left, crop_bottom, crop_width, crop_height)
                )
                or crop_width <= 0
                or crop_height <= 0
            ):
                raise ValueError("PDF 页面可见区域无效，无法调整为 A4。")

            scale = min(a4_width / crop_width, a4_height / crop_height)
            translate_x = (a4_width - crop_width * scale) / 2 - crop_left * scale
            translate_y = (a4_height - crop_height * scale) / 2 - crop_bottom * scale
            output_page = writer.add_blank_page(width=a4_width, height=a4_height)
            output_page.merge_transformed_page(
                page,
                Transformation(
                    ctm=(scale, 0, 0, scale, translate_x, translate_y)
                ),
            )
            output_page.cropbox = RectangleObject((0, 0, a4_width, a4_height))
            output_page.bleedbox = RectangleObject((0, 0, a4_width, a4_height))
            output_page.trimbox = RectangleObject((0, 0, a4_width, a4_height))
            output_page.artbox = RectangleObject((0, 0, a4_width, a4_height))
        writer.write(output)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("无法生成 A4 PDF，请检查源文件后重试。") from error
    return output.getvalue()


def split_pdf(
    source: str | Path,
    output_dir: str | Path,
    ranges: Sequence[Sequence[int]],
) -> list[Path]:
    """Write one PDF per 0-based page-index group as ``split-01.pdf``, etc."""
    source_path = Path(source)
    directory = Path(output_dir)
    if not ranges:
        raise ValueError("拆分至少需要指定一个页码范围。")

    results = [directory / f"split-{number:02d}.pdf" for number in range(1, len(ranges) + 1)]
    for result in results:
        _ensure_output_is_not_input(result, [source_path])

    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        with ExitStack() as stack:
            reader = _open_pdf(stack, source_path)
            page_count = len(reader.pages)
            for result, page_indexes in zip(results, ranges, strict=True):
                indexes = _validate_indexes(page_indexes, page_count)
                writer = PdfWriter()
                for index in indexes:
                    writer.add_page(reader.pages[index])
                _write_pdf(writer, result)
                written.append(result)
    except Exception:
        for result in written:
            result.unlink(missing_ok=True)
        raise
    return results


def rotate_pdf(
    source: str | Path,
    output: str | Path,
    pages: Sequence[int],
    angle: int,
) -> Path:
    """Rotate selected 0-based page indexes clockwise and copy other pages."""
    if angle not in _ROTATIONS:
        raise ValueError("旋转角度仅支持 90、180 或 270 度。")

    source_path = Path(source)
    destination = Path(output)
    _ensure_output_is_not_input(destination, [source_path])

    writer = PdfWriter()
    with ExitStack() as stack:
        reader = _open_pdf(stack, source_path)
        indexes = _validate_indexes(pages, len(reader.pages))
        if len(set(indexes)) != len(indexes):
            raise ValueError("旋转页面不能重复指定。")
        selected = set(indexes)
        for index, page in enumerate(reader.pages):
            copied_page = writer.add_page(page)
            if index in selected:
                copied_page.rotate(angle)
        _write_pdf(writer, destination)
    return destination


def rotate_pages_bytes(source: bytes, pages: Sequence[int], angle: int) -> bytes:
    """Rotate selected 0-based page indexes and return all pages as PDF bytes."""
    if angle not in _ROTATIONS:
        raise ValueError("旋转角度仅支持 90、180 或 270 度。")

    reader = _open_pdf_bytes(source)
    indexes = _validate_indexes(pages, len(reader.pages))
    if len(set(indexes)) != len(indexes):
        raise ValueError("旋转页面不能重复指定。")

    selected = set(indexes)
    writer = PdfWriter()
    output = BytesIO()
    try:
        for index, page in enumerate(reader.pages):
            copied_page = writer.add_page(page)
            if index in selected:
                copied_page.rotate(angle)
        writer.write(output)
    except (OSError, PdfReadError, EOFError, ValueError) as error:
        raise ValueError("无法生成旋转后的 PDF，请检查源文件后重试。") from error
    return output.getvalue()


def create_demo_pdf(output: str | Path) -> Path:
    """Create a small, self-contained PDF with distinct searchable markers."""
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
    except ImportError as error:
        raise RuntimeError("生成演示文件需要安装 reportlab。") from error

    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    buffer = tempfile.SpooledTemporaryFile()
    try:
        document = canvas.Canvas(buffer, pagesize=letter, pageCompression=0)
        for page_number in range(1, 4):
            document.setFont("Helvetica", 20)
            document.drawString(72, 720, f"PDFQUAY DEMO PAGE {page_number}")
            document.setFont("Helvetica", 12)
            document.drawString(72, 690, f"Searchable marker: SAMPLE-{page_number:02d}")
            document.showPage()
        document.save()
        buffer.seek(0)
        _write_bytes(destination, buffer.read())
    finally:
        buffer.close()
    return destination


def _open_pdf(stack: ExitStack, source: Path) -> PdfReader:
    try:
        stream = stack.enter_context(source.open("rb"))
        reader = PdfReader(stream, strict=False)
    except Exception as error:
        raise ValueError(f"无法读取 PDF：{source}。文件可能已损坏或格式不受支持。") from error
    try:
        encrypted = reader.is_encrypted
    except Exception as error:
        raise ValueError(f"无法读取 PDF：{source}。文件可能已损坏或格式不受支持。") from error
    if encrypted:
        raise ValueError(f"不支持加密 PDF：{source}。请先解除密码保护。")
    try:
        page_count = len(reader.pages)
    except Exception as error:
        raise ValueError(f"无法读取 PDF：{source}。文件可能已损坏或格式不受支持。") from error
    if page_count == 0:
        raise ValueError(f"PDF 中没有可处理的页面：{source}。")
    return reader


def _open_pdf_bytes(source: bytes) -> PdfReader:
    if not isinstance(source, bytes):
        raise ValueError("PDF 数据格式无效。")
    try:
        reader = PdfReader(BytesIO(source), strict=False)
    except Exception as error:
        raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error
    try:
        encrypted = reader.is_encrypted
    except Exception as error:
        raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error
    if encrypted:
        raise ValueError("不支持加密 PDF。请先解除密码保护。")
    try:
        page_count = len(reader.pages)
    except Exception as error:
        raise ValueError("无法读取 PDF，请选择有效的 PDF 文件。") from error
    if page_count < 1:
        raise ValueError("PDF 中没有可处理的页面。")
    return reader


def _validate_indexes(pages: Iterable[int], page_count: int) -> list[int]:
    indexes = list(pages)
    if not indexes:
        raise ValueError("请至少选择一个页面。")
    for index in indexes:
        if isinstance(index, bool) or not isinstance(index, int):
            raise ValueError("页面索引必须是整数。")
        if index < 0 or index >= page_count:
            raise ValueError(f"页面索引 {index} 超出 PDF 页数范围。")
    return indexes


def _ensure_output_is_not_input(output: Path, inputs: Sequence[Path]) -> None:
    destination = output.resolve()
    if any(destination == source.resolve() for source in inputs):
        raise ValueError("输出路径不能覆盖原始 PDF 文件。")


def _write_pdf(writer: PdfWriter, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=output.parent, prefix=f".{output.name}.", suffix=".tmp", delete=False
        ) as stream:
            temporary = stream.name
            writer.write(stream)
        os.replace(temporary, output)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _write_bytes(output: Path, content: bytes) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=output.parent, prefix=f".{output.name}.", suffix=".tmp", delete=False
        ) as stream:
            temporary = stream.name
            stream.write(content)
        os.replace(temporary, output)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
