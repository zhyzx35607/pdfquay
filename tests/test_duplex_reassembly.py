"""双面扫描页面映射与重组的核心行为测试。"""

from __future__ import annotations

from io import BytesIO
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.page_organizer import duplex_page_mapping, reassemble_duplex_pages


def make_pdf(side: str, page_specs: list[tuple[int, int, int]]) -> bytes:
    document = pymupdf.open()
    for page_number, (width, height, rotation) in enumerate(page_specs, start=1):
        page = document.new_page(width=width, height=height)
        page.insert_text((24, 48), f"{side}-{page_number}")
        page.set_rotation(rotation)
    data = document.tobytes()
    document.close()
    return data


def read_page_properties(pdf_data: bytes) -> list[tuple[str, float, float, int]]:
    reader = PdfReader(BytesIO(pdf_data))
    return [
        (
            page.extract_text().strip(),
            float(page.mediabox.width),
            float(page.mediabox.height),
            int(page.get("/Rotate", 0)),
        )
        for page in reader.pages
    ]


class DuplexPageMappingTest(unittest.TestCase):
    def test_interleaves_equal_and_one_short_back_inputs(self):
        self.assertEqual(
            duplex_page_mapping(3, 3),
            [
                {"output_page": 1, "side": "front", "source_page": 1},
                {"output_page": 2, "side": "back", "source_page": 1},
                {"output_page": 3, "side": "front", "source_page": 2},
                {"output_page": 4, "side": "back", "source_page": 2},
                {"output_page": 5, "side": "front", "source_page": 3},
                {"output_page": 6, "side": "back", "source_page": 3},
            ],
        )
        self.assertEqual(
            [
                entry["source_page"]
                for entry in duplex_page_mapping(3, 3, reverse_back=True)
                if entry["side"] == "back"
            ],
            [3, 2, 1],
        )
        self.assertEqual(len(duplex_page_mapping(3, 2)), 5)
        self.assertEqual(len(duplex_page_mapping(1, 1)), 2)

    def test_rejects_invalid_page_counts(self):
        for front_count, back_count in (
            (0, 0),
            (0, 1),
            (1, 0),
            (1, 2),
            (2, 3),
        ):
            with self.subTest(front_count=front_count, back_count=back_count):
                with self.assertRaises(ValueError):
                    duplex_page_mapping(front_count, back_count)

    def test_reassembles_interleaved_pages_preserving_content_size_and_rotation(self):
        front_specs = [(200, 300, 90), (220, 320, 180), (240, 340, 270)]
        back_specs = [(260, 360, 180), (280, 380, 270), (300, 400, 90)]

        for back_count in (3, 2):
            front_pdf = make_pdf("front", front_specs)
            back_pdf = make_pdf("back", back_specs[:back_count])
            original_sources = (front_pdf, back_pdf)
            source_properties = {
                "front": read_page_properties(front_pdf),
                "back": read_page_properties(back_pdf),
            }

            for reverse_back in (False, True):
                with self.subTest(back_count=back_count, reverse_back=reverse_back):
                    mapping = duplex_page_mapping(3, back_count, reverse_back)
                    result = reassemble_duplex_pages(front_pdf, back_pdf, mapping)
                    expected = [
                        source_properties[entry["side"]][entry["source_page"] - 1]
                        for entry in mapping
                    ]
                    self.assertEqual(read_page_properties(result), expected)
                    self.assertEqual((front_pdf, back_pdf), original_sources)

    def test_rejects_incomplete_duplicate_and_noncanonical_mappings(self):
        front_pdf = make_pdf("front", [(200, 300, 0), (220, 320, 0)])
        back_pdf = make_pdf("back", [(240, 340, 0), (260, 360, 0)])
        valid_mapping = duplex_page_mapping(2, 2)
        invalid_mappings = (
            valid_mapping[:1],
            [
                {"output_page": 1, "side": "front", "source_page": 1},
                {"output_page": 2, "side": "front", "source_page": 1},
            ],
            [
                {"output_page": 1, "side": "front", "source_page": 1},
                {"output_page": 2, "side": "back", "source_page": 1},
                {"output_page": 3, "side": "back", "source_page": 2},
                {"output_page": 4, "side": "front", "source_page": 2},
            ],
            [
                {"output_page": True, "side": "front", "source_page": 1},
                *valid_mapping[1:],
            ],
            [
                {"output_page": 1, "side": [], "source_page": 1},
                *valid_mapping[1:],
            ],
        )

        for mapping in invalid_mappings:
            with self.subTest(mapping=mapping):
                with self.assertRaises(ValueError):
                    reassemble_duplex_pages(front_pdf, back_pdf, mapping)

    def test_rejects_illegal_source_page_count_difference(self):
        front_pdf = make_pdf("front", [(200, 300, 0)])
        back_pdf = make_pdf("back", [(240, 340, 0), (260, 360, 0)])

        with self.assertRaises(ValueError):
            reassemble_duplex_pages(front_pdf, back_pdf, duplex_page_mapping(1, 2))


if __name__ == "__main__":
    unittest.main()
