"""真实 CLI 页面整理冒烟测试。"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "acceptance" / "organize-sample.pdf"


class PageOrganizerCliSmokeTest(unittest.TestCase):
    def test_cli_orders_pages_rotates_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pdf"
            output = Path(directory) / "organized.pdf"
            source.write_bytes(SAMPLE.read_bytes())
            source_hash = hashlib.sha256(source.read_bytes()).digest()

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pdfquay",
                    "organize",
                    str(source),
                    "-o",
                    str(output),
                    "--order",
                    "3,1,4",
                    "--rotate",
                    "4:90",
                ],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.is_file())
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), source_hash)

            reader = PdfReader(str(output))
            self.assertEqual(len(reader.pages), 3)
            self.assertEqual(
                [page.extract_text().splitlines()[0] for page in reader.pages],
                ["ORGANIZE-PAGE-3", "ORGANIZE-PAGE-1", "ORGANIZE-PAGE-4"],
            )
            self.assertEqual([page.get("/Rotate", 0) for page in reader.pages], [0, 0, 90])

            with pymupdf.open(output) as document:
                self.assertEqual(document.page_count, 3)
                self.assertEqual([page.rotation for page in document], [0, 0, 90])
                self.assertGreater(document[2].rect.height, document[2].rect.width)


if __name__ == "__main__":
    unittest.main()
