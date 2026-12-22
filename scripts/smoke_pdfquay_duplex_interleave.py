#!/usr/bin/env python3
"""启动本机 PDFQuay，并用真实浏览器验收双面扫描交错合并。"""

from smoke_duplex_scan_interleave import run_duplex_interleave_smoke


def main() -> None:
    run_duplex_interleave_smoke()


if __name__ == "__main__":
    main()
