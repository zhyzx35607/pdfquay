# CI 红灯修复与 PDF 下载恢复证据（Round 2）

核验日期：2026-12-14。代码修复提交：`32081c4197587d81f8beed8421ebceaddb4cd9b9`。本目录保存该提交的本地 CI 命令输出、原失败复现记录，以及网页上传、处理、下载的冒烟产物。

## 原失败运行与日志可读性

- 失败运行：<https://github.com/zhyzx35607/pdfquay/actions/runs/49253716119>
- 失败 Job：<https://github.com/zhyzx35607/pdfquay/actions/runs/49253716119/job/151529962217>
- 失败步骤日志页：<https://github.com/zhyzx35607/pdfquay/commit/b07498a083706f30d88a451d0f7c82249f863d81/checks/151529962217/logs/7>
- 该运行对应的完整失败提交 SHA：`b07498a083706f30d88a451d0f7c82249f863d81`。匿名可见的 Job 摘要将 `Run python tests/e2e_smoke.py` 标记为失败。
- **原始 GitHub Actions 完整日志不可读取**：当前环境没有 GitHub CLI 登录态（`gh auth status` 显示未登录）；匿名 REST API 请求因额度耗尽返回 HTTP 403，正文为 `API rate limit exceeded` 且 `x-ratelimit-remaining: 0`；尝试打开原失败步骤的日志端点则返回 HTTP 404 和 `Not Found`。因此不能声称下方堆栈是远端原始堆栈，也不提交伪造或不完整的远端日志。远端步骤失败信息来自可见 Job 摘要；以下保存的是用失败版本测试代码在本地复现得到的完整异常堆栈。

## 已核验根因与本地失败堆栈

根因是端到端测试的页面标题断言落后于页面文案：失败版本 `tests/e2e_smoke.py` 仍断言页面包含“给 PDF 加上页码”，而当时模板标题已经是“整理 PDF 页面与章节”。本地复现以 `AssertionError` 直接失败；修复后的断言改为匹配实际标题。此断言失败发生在 UI 冒烟中，不是 PDF 生成器或下载接口处理失败。

复现完整命令见 [`original-failure-reproduction/command.txt`](original-failure-reproduction/command.txt)，退出码为 `1`。堆栈见 [`original-failure-reproduction/traceback.log`](original-failure-reproduction/traceback.log)：

```text
Traceback (most recent call last):
  File "/tmp/pdfquay-original-e2e.py", line 282, in <module>
    main()
  File "/tmp/pdfquay-original-e2e.py", line 222, in main
    assert "给 PDF 加上页码" in interface
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError
```

## 工作流命令本地结果

按 `.github/workflows/ci.yml` 中的原命令，在 Python 3.11.18 环境依次执行，五条命令退出码均为 `0`（100% 通过）：

| 工作流步骤 | 原样执行的命令 | 退出码 | 完整输出 |
| --- | --- | ---: | --- |
| 安装 | `python -m pip install --no-cache-dir .` | 0 | [`workflow-logs/01-pip-install.log`](workflow-logs/01-pip-install.log) |
| 编译 | `python -m compileall -q pdfquay` | 0 | [`workflow-logs/02-compileall.log`](workflow-logs/02-compileall.log) |
| 单元测试 | `python -m unittest discover -s tests -v` | 0 | [`workflow-logs/03-unittest.log`](workflow-logs/03-unittest.log)，8 项通过 |
| E2E 冒烟 | `python tests/e2e_smoke.py` | 0 | [`workflow-logs/04-e2e.log`](workflow-logs/04-e2e.log) |
| CLI 帮助 | `python -m pdfquay --help` | 0 | [`workflow-logs/05-help.log`](workflow-logs/05-help.log) |

每条命令及退出码另见 [`workflow-logs/status.tsv`](workflow-logs/status.tsv) 与对应 `.command.txt` 文件。

## 网页 PDF 处理与下载冒烟

- 完整命令：`TMPDIR=/tmp/pdfquay-smoke-ci-round2-20261214 bash scripts/smoke_pdf_ci_recovery.sh`；退出码 `0`。记录见 [`smoke/command.txt`](smoke/command.txt)、[`smoke/exit_code.txt`](smoke/exit_code.txt) 和 [`smoke/run.log`](smoke/run.log)。
- 临时产物目录：`/tmp/pdfquay-smoke-ci-round2-20261214/pdfquay-smoke-recovery.isIhtG/artifacts/`。
- 下载文件 `downloaded.pdf` 经 `pdfinfo` 核验共 2 页，经 `pdftotext -layout` 核对样例内容分别为 `PDFQUAY-SMOKE-PAGE-1` 与 `PDFQUAY-SMOKE-PAGE-2`，页脚页码分别为 `1` 和 `2`。冒烟日志中的 pypdf 回读检查也确认 2 页、样例文字和页脚页码均符合预期。
- 浏览器冒烟记录 0 个 `console.error`、`pageerror` 或 HTTP 5xx；应用日志记录上传后处理请求成功。
- 两张浏览器截图已随证据提交并目视核验：处理前 [`smoke/page-before-download.png`](smoke/page-before-download.png)，下载完成后 [`smoke/page-after-download.png`](smoke/page-after-download.png)。下载 PDF 与完整冒烟日志也保存在 `smoke/`。

