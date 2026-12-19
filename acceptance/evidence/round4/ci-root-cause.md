# CI 根因与恢复验收记录

## 官方失败运行

本记录区分官方失败运行与本地修复后的验收结果，不把本地通过描述成远端已经绿灯。

| 项目 | 事实 |
| --- | --- |
| Workflow | `Python CI` |
| Run | `#75`，run ID `50513858951` |
| 提交 | `bb400a5b93e38587f1e7af6af1e4232d19b9fb9b` |
| 原分支 | `ai/auto-20261219-pdfquay-merge-reorder` |
| UTC 时间 | `2026-12-19 16:54:46` 至 `16:55:40` |
| 结论 | `failure` |
| Job | `verify`，job ID `155863884812` |
| 失败步骤 | 第 16 步：`Run python scripts/smoke_pdf_merge_reorder.py` |
| 失败时间 | `2026-12-19 16:55:37 UTC` |

官方运行页面：

- https://github.com/zhyzx35607/pdfquay/actions/runs/50513858951
- https://github.com/zhyzx35607/pdfquay/actions/runs/50513858951/job/155863884812
- https://github.com/zhyzx35607/pdfquay/actions/runs/50513858951/job/155863884812#step:16:1

审计材料的完整性校验：

- 官方日志 ZIP `original-run-50513858951.log.zip` SHA-256：`36941fcbfaa42cd20ae49ccc72686e42cfd8698d3aa81f7c169677f5e8cb5ff4`
- 完整 `original-verify.log` SHA-256：`80402c8335e9663f11b1b3be34fcc0fe04b4f6cf783d026b5e4916dc564efbfa`
- `original-failed-step.log` 保存完整日志第 693–706 行，内容从 `Traceback (most recent call last):` 到 `##[error]Process completed with exit code 1.`，未改写路径或时间戳。

## 根因

失败发生在浏览器启动和任何业务交互之前。原提交中的 `scripts/smoke_pdf_merge_reorder.py` 把浏览器目录硬编码为 `/root/.cache/ms-playwright`，随后在 `BROWSER_PATH.is_dir()` 中执行 `stat()`。GitHub Actions runner 不是 root，访问该目录时抛出 `PermissionError: [Errno 13] Permission denied`，所以脚本没有进入上传、预览、下载或 PDF 页序断言。

因此，这次官方失败是冒烟脚本的运行环境路径/权限假设错误，不是 PDF API、合并实现或页面重排逻辑失败。第 8 步 `python -m unittest discover -s tests -v` 成功；第 15 步 `python scripts/smoke_ordered_pdf_merge.py` 也成功，并输出 `PDFQuay 有序合并 HTTP 冒烟测试通过`。第 16 步在检查根目录时即退出，不能从该运行推断真实浏览器 UI 或下载 PDF 的结果。

## 恢复边界

- 浏览器定位改为使用 Playwright Python 包提供的 Chromium、显式 `PLAYWRIGHT_BROWSERS_PATH`，或当前用户的 `~/.cache/ms-playwright`，不再假定 `/root`。
- 本地还处理了一个独立的启动前置条件：过长的 `$TMPDIR` 会让 Chromium Unix socket 路径超出限制。脚本为浏览器创建临时目录，保持目录文件描述符打开，并通过 `/proc/<pid>/fd/<fd>` 短别名临时设置 `TMPDIR`。这不是原始官方 CI 的 root-cache 权限根因。
- 页面来源文字另有真实 CSS 缺陷：`.merge-page-row` 原先声明 `27px minmax(0, 1fr) auto` 三列，但实际只有页面选择器和 controls 两个子元素，导致文件名及“输出第 N 页 · 原第 N 页”被压缩或裁切。现改为 `minmax(0, 1fr) auto` 两列，并在 `1280px` 和 `390px` 宽度下检查文字没有裁切。

## 本地真实浏览器验收

本地修复后的证据位于 `acceptance/evidence/round4/ordered-merge-browser/`：

- 使用真实 Chromium 和页面 UI 上传两份各两页的 PDF，仅通过页面上移按钮调整顺序，最终 UI 页序为 `B1, A1, B2, A2`。
- 本地浏览器流程实际调用 `/api/merge/info`、`/api/merge/preview` 和 `/api/merge/download`，记录均为 HTTP `200`；这证明修复后的本地 API/UI 路径可用，但不改变官方第 16 步尚未执行到 API 的事实。
- 下载结果恰好 4 页；`pypdf` 核对每页唯一标记、完整文本和渲染像素均与对应源页一致。
- 两份源 PDF 操作前后的原始字节和 SHA-256 完全一致。
- `console.error`、`pageerror` 和 HTTP 5xx 数量均为 `0`；服务已停止，临时源文件夹具已清理。

上述是当前工作树的本地修复证据，不是官方 run `50513858951` 第 16 步已重新执行成功的证明，也不代表远端已有修复后的绿灯运行。

## GitHub 配置边界

- 原 PR `#54` 已关闭；恢复分支没有 PR，远端 ref 返回 404。
- `main` 未保护：`protected=false`；branch protection 返回 404，effective rules 为 `[]`，repository rulesets 为 `[]`。
- 没有配置 required checks 或 status contexts。因此只能说 `verify` 是现有 job/check 名称，不能说它已经是仓库配置的 required check。
- GitHub Actions 已启用；仓库当前唯一 workflow 是处于 `active` 状态的 `Python CI`。
