"""双面扫描页面映射与重组的核心行为测试。"""

from __future__ import annotations

from io import BytesIO
import unittest

import pymupdf
from pypdf import PdfReader

from pdfquay.page_organizer import duplex_page_mapping, reassemble_duplex_pages
from pdfquay.web import create_app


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

    def test_interleaves_odd_page_input_with_explicit_trailing_front_page(self):
        self.assertEqual(
            duplex_page_mapping(3, 2),
            [
                {"output_page": 1, "side": "front", "source_page": 1},
                {"output_page": 2, "side": "back", "source_page": 1},
                {"output_page": 3, "side": "front", "source_page": 2},
                {"output_page": 4, "side": "back", "source_page": 2},
                {"output_page": 5, "side": "front", "source_page": 3},
            ],
        )
        self.assertEqual(
            duplex_page_mapping(3, 2, reverse_back=True),
            [
                {"output_page": 1, "side": "front", "source_page": 1},
                {"output_page": 2, "side": "back", "source_page": 2},
                {"output_page": 3, "side": "front", "source_page": 2},
                {"output_page": 4, "side": "back", "source_page": 1},
                {"output_page": 5, "side": "front", "source_page": 3},
            ],
        )

    def test_mapping_includes_uploaded_source_file_names(self):
        front_name = "client batch 07 - front pages.pdf"
        back_name = "client batch 07 - back pages.pdf"

        mapping = duplex_page_mapping(2, 2, source_names=(front_name, back_name))

        self.assertEqual(
            mapping,
            [
                {
                    "output_page": 1,
                    "side": "front",
                    "source_page": 1,
                    "source_file": front_name,
                },
                {
                    "output_page": 2,
                    "side": "back",
                    "source_page": 1,
                    "source_file": back_name,
                },
                {
                    "output_page": 3,
                    "side": "front",
                    "source_page": 2,
                    "source_file": front_name,
                },
                {
                    "output_page": 4,
                    "side": "back",
                    "source_page": 2,
                    "source_file": back_name,
                },
            ],
        )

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
        mapping = duplex_page_mapping(1, 1)

        for front_count, back_count in ((1, 2), (2, 3), (3, 1), (4, 2)):
            with self.subTest(front_count=front_count, back_count=back_count):
                front_pdf = make_pdf("front", [(200, 300, 0)] * front_count)
                back_pdf = make_pdf("back", [(240, 340, 0)] * back_count)

                with self.assertRaises(ValueError) as error:
                    reassemble_duplex_pages(front_pdf, back_pdf, mapping)

                self.assertIn("页数不匹配", str(error.exception))


class DuplexWebTest(unittest.TestCase):
    def setUp(self):
        app = create_app()
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def _post_duplex(
        self,
        endpoint: str,
        front_pdf: bytes,
        back_pdf: bytes,
        *,
        reverse_back: bool = False,
        front_name: str = "front-pages.pdf",
        back_name: str = "back-pages.pdf",
    ):
        return self.client.post(
            endpoint,
            data={
                "front": (BytesIO(front_pdf), front_name),
                "back": (BytesIO(back_pdf), back_name),
                "reverse_back": "true" if reverse_back else "false",
            },
            content_type="multipart/form-data",
        )

    def test_info_and_download_follow_normal_reverse_and_odd_mappings(self):
        front_specs = [(200, 300, 90), (220, 320, 180), (240, 340, 270)]
        back_specs = [(260, 360, 180), (280, 380, 270)]
        front_pdf = make_pdf("front", front_specs)
        back_pdf = make_pdf("back", back_specs)
        original_sources = (front_pdf, back_pdf)
        front_name = "client batch 07 - front pages.pdf"
        back_name = "client batch 07 - back pages.pdf"
        source_properties = {
            "front": read_page_properties(front_pdf),
            "back": read_page_properties(back_pdf),
        }

        for reverse_back in (False, True):
            with self.subTest(reverse_back=reverse_back):
                info = self._post_duplex(
                    "/api/duplex/info",
                    front_pdf,
                    back_pdf,
                    reverse_back=reverse_back,
                    front_name=front_name,
                    back_name=back_name,
                )

                self.assertEqual(info.status_code, 200)
                payload = info.get_json()
                self.assertTrue(payload["valid"])
                expected_mapping = duplex_page_mapping(
                    3,
                    2,
                    reverse_back,
                    source_names=(front_name, back_name),
                )
                self.assertEqual(payload["front_pages"], 3)
                self.assertEqual(payload["back_pages"], 2)
                self.assertEqual(payload["output_pages"], 5)
                self.assertEqual(payload["reverse_back"], reverse_back)
                self.assertEqual(payload["mapping"], expected_mapping)
                self.assertTrue(
                    all(
                        entry["source_file"]
                        == (front_name if entry["side"] == "front" else back_name)
                        for entry in payload["mapping"]
                    )
                )

                download = self._post_duplex(
                    "/api/duplex/download",
                    front_pdf,
                    back_pdf,
                    reverse_back=reverse_back,
                    front_name=front_name,
                    back_name=back_name,
                )
                self.assertEqual(download.status_code, 200)
                self.assertEqual(download.mimetype, "application/pdf")
                expected_properties = [
                    source_properties[entry["side"]][entry["source_page"] - 1]
                    for entry in payload["mapping"]
                ]
                self.assertEqual(read_page_properties(download.data), expected_properties)

        self.assertEqual((front_pdf, back_pdf), original_sources)

    def test_info_reports_mismatched_page_counts_and_download_rejects_them(self):
        front_pdf = make_pdf("front", [(200, 300, 0), (220, 320, 0), (240, 340, 0)])
        back_pdf = make_pdf("back", [(260, 360, 0)])

        info = self._post_duplex("/api/duplex/info", front_pdf, back_pdf)
        self.assertEqual(info.status_code, 200)
        info_payload = info.get_json()
        self.assertFalse(info_payload["valid"])
        self.assertIn("页数不匹配", info_payload["error"])

        download = self._post_duplex("/api/duplex/download", front_pdf, back_pdf)
        self.assertEqual(download.status_code, 400)
        download_payload = download.get_json()
        self.assertIsInstance(download_payload, dict)
        self.assertIn("页数不匹配", download_payload["error"])


if __name__ == "__main__":
    unittest.main()
