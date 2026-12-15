"""PDF page operations used by the command-line and web interfaces."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Iterable, Sequence
from contextlib import ExitStack
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

_PAGE_RANGE = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")
_ROTATIONS = {90, 180, 270}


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

        first = int(match.group(1))
        last = int(match.group(2) or first)
        if first < 1 or last < 1:
            raise ValueError("页码必须从 1 开始。")
        if first > last:
            raise ValueError(f"页码范围不能倒序：{piece!r}。")
        if last > page_count:
            raise ValueError(f"页码 {last} 超出 PDF 的总页数 {page_count}。")
        pages.extend(range(first - 1, last))

    return pages


def parse_split_ranges(spec: str, page_count: int) -> list[list[int]]:
    """Parse comma-separated output ranges into 0-based page-index groups.

    A comma separates output files for splitting.  Each item can be one
    1-based page number or an inclusive range, such as ``"1-2,4,7-8"``.
    Page order within each group is preserved.
    """
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("请至少指定一个页码范围。")
    if page_count < 1:
        raise ValueError("PDF 中没有可处理的页面。")

    groups: list[list[int]] = []
    for piece in spec.split(","):
        piece = piece.strip()
        if not piece:
            raise ValueError("页码范围不能为空。")
        groups.append(parse_page_ranges(piece, page_count))
    return groups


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
            reader = _open_pdf(stack, source)
            for page in reader.pages:
                writer.add_page(page)
        _write_pdf(writer, destination)
    return destination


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


def split_pdf(
    source: str | Path,
    output_dir: str | Path,
    ranges: Sequence[Sequence[int]],
) -> list[Path]:
    """Write one PDF per 0-based page-index group as ``split-01.pdf``, etc."""
    source_path = Path(source)
    directory = Path(output_dir)
    range_groups = list(ranges)
    if not range_groups:
        raise ValueError("拆分至少需要指定一个页码范围。")

    with ExitStack() as stack:
        reader = _open_pdf(stack, source_path)
        return _split_pdf_reader(source_path, directory, reader, range_groups)


def split_pdf_by_ranges(
    source: str | Path, output_dir: str | Path, spec: str
) -> list[Path]:
    """Split a PDF using comma-separated 1-based ranges.

    Each comma-separated item becomes one output PDF.  For example,
    ``"1-2,4-5,6"`` writes three files containing pages 1-2, 4-5, and 6.
    """
    source_path = Path(source)
    directory = Path(output_dir)
    with ExitStack() as stack:
        reader = _open_pdf(stack, source_path)
        ranges = parse_split_ranges(spec, len(reader.pages))
        return _split_pdf_reader(source_path, directory, reader, ranges)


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


def _split_pdf_reader(
    source: Path,
    directory: Path,
    reader: PdfReader,
    ranges: Sequence[Sequence[int]],
) -> list[Path]:
    """Write validated page groups from an already-open reader."""
    results = [directory / f"split-{number:02d}.pdf" for number in range(1, len(ranges) + 1)]
    for result in results:
        _ensure_output_is_not_input(result, [source])

    # Validate every group before writing any output so a bad later range
    # cannot leave an incomplete set of split files behind.
    indexes_by_group = [_validate_indexes(page_indexes, len(reader.pages)) for page_indexes in ranges]
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        for result, indexes in zip(results, indexes_by_group, strict=True):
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


def _open_pdf(stack: ExitStack, source: Path) -> PdfReader:
    try:
        stream = stack.enter_context(source.open("rb"))
        reader = PdfReader(stream, strict=False)
        if reader.is_encrypted:
            raise ValueError(f"不支持加密 PDF：{source}。请先解除密码保护。")
        if len(reader.pages) == 0:
            raise ValueError(f"PDF 中没有可处理的页面：{source}。")
        return reader
    except ValueError:
        raise
    except (OSError, PdfReadError, EOFError) as error:
        raise ValueError(f"无法读取 PDF：{source}。文件可能已损坏或格式不受支持。") from error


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
