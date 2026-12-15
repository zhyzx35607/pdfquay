from pathlib import Path
import sys

import pymupdf

output = Path(sys.argv[1])
with pymupdf.open() as document:
    for index in range(1, 3):
        page = document.new_page(width=612, height=792)
        page.insert_text((72, 100), f"PDFQUAY-SMOKE-PAGE-{index}", fontsize=18)
    document.save(output)
print(f"已生成两页脱敏样例：{output}")
