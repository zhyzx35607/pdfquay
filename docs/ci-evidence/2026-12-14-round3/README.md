# 第三轮 CI 与脱敏核验

核验日期：2026-12-14。核验目标为修复后的 PDFQuay 工作树；工作流命令以 Python 3.11.18 逐条按 `.github/workflows/ci.yml` 原样执行，五项均以退出码 `0` 完成。

| 工作流步骤 | 原样命令 | 结果 |
| --- | --- | ---: |
| 安装 | `python -m pip install --no-cache-dir .` | 0 |
| 编译 | `python -m compileall -q pdfquay` | 0 |
| 单元测试 | `python -m unittest discover -s tests -v` | 0（8 项通过） |
| E2E 冒烟 | `python tests/e2e_smoke.py` | 0 |
| CLI 帮助 | `python -m pdfquay --help` | 0 |

完整输出、命令和退出状态见 [`workflow-logs/`](workflow-logs/)；汇总见 [`workflow-logs/status.tsv`](workflow-logs/status.tsv)。

脱敏核验确认 `acceptance/sample.pdf` 与 `acceptance/downloaded.pdf` 的正文仅含 `SAMPLE PAGE 1` 至 `SAMPLE PAGE 6` 和页码，未发现文档标题、作者、主题、关键字等 PDF 元数据。Round 2 的浏览器端到端证据还记录了匿名样例 PDF 的网页上传、处理、下载、两页回读及零浏览器错误，见 [`../2026-12-14-round2/README.md`](../2026-12-14-round2/README.md)。
