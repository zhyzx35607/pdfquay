from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from pdfquay.core import extract_pages, parse_page_ranges


def create_pdf(path: Path, markers: list[str]) -> None:
    document = canvas.Canvas(str(path))
    for marker in markers:
        document.drawString(72, 720, marker)
        document.showPage()
    document.save()


def test_page_ranges_preserve_requested_order() -> None:
    assert parse_page_ranges("3, 1-2,5", 5) == [2, 0, 1, 4]


@pytest.mark.parametrize("spec", ["0", "4", "3-1", "", "1,,2"])
def test_page_ranges_reject_invalid_input(spec: str) -> None:
    with pytest.raises(ValueError):
        parse_page_ranges(spec, 3)


def test_extract_preserves_source_and_requested_page_order(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    output = tmp_path / "extracted.pdf"
    create_pdf(source, ["PAGE-ONE", "PAGE-TWO", "PAGE-THREE"])
    source_hash = hashlib.sha256(source.read_bytes()).digest()

    extract_pages(source, output, parse_page_ranges("3,1", 3))

    assert [page.extract_text().strip() for page in PdfReader(str(output)).pages] == [
        "PAGE-THREE",
        "PAGE-ONE",
    ]
    assert hashlib.sha256(source.read_bytes()).digest() == source_hash
