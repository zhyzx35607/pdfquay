"""Run the ordered PDF merge HTTP smoke test."""

from __future__ import annotations

import runpy
from pathlib import Path


SMOKE_SCRIPT = Path(__file__).with_name("smoke_ordered_pdf_merge.py")


if __name__ == "__main__":
    runpy.run_path(str(SMOKE_SCRIPT), run_name="__main__")
