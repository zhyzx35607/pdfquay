# 目标 CI 失败运行调查记录

## 目标运行与官方日志边界

- 目标 GitHub Actions 运行：[#93 / 50641614320](https://github.com/zhyzx35607/pdfquay/actions/runs/50641614320)
- 目标运行 `head_sha`：`142d1a1290bcbf67023e3b3c754ff17304b82b63`
- 官方页面可见信息：2026-12-20 打开运行页时确认状态为 `Failure`；`verify` job 的 annotation 指出 `python -m unittest discover -s tests -v` 退出码 1。GitHub 页面同时提示“Sign in to view logs”；未认证 GitHub REST API 请求返回 HTTP 403（匿名 API rate limit），本机 `gh run view` 因没有 GitHub CLI 登录或 `GH_TOKEN` 以退出码 4 结束。
- 官方完整 stdout/stderr 和官方首个失败测试用例：仍未取得。下面的首个用例及 traceback 是对同一 `head_sha` 的本地完整复现，不冒充官方日志；要把这份完整日志与首错归属到官方运行，仍需可访问该仓库的 GitHub 认证。

## 相同环境下的 unittest A/B

两次均在 Python 3.11.18、同一个 `.tmp/round5-ci-venv` 及相同已安装依赖下执行完全相同的命令：

```text
python -m unittest discover -s tests -v
```

- 失败版本 `142d1a1290bcbf67023e3b3c754ff17304b82b63`：95 项、2 项失败；完整 stdout/stderr 和退出码保存在 [`unittest-target-142d1a1.log`](unittest-target-142d1a1.log)。首个失败用例是 `test_download_returns_only_selected_chapters_with_unique_chinese_names` 的 `name='重复标题 (2).pdf'` 子用例：旧断言期待 1 页，接口实际返回 2 页（`PAGE-5`、`PAGE-6`）。这是测试对重复标题章节范围的预期错误，不是下载接口丢页；修复将断言改为精确文件名、页数及页序。
- 同一失败版本的第二项失败是 `test_preview_rejects_multiple_root_bookmarks_on_same_page`：测试要求错误文案包含“同一页”，当时实现写“同一物理页”。补丁在原有描述后加入“（同一页）”，保留原语义并满足测试契约。
- 修复版本 `18855ee9bb35314d1e5dc0970f85dbb8dfccdbac`：同环境同命令 95 项全部通过；完整日志为 [`unittest-fixed-18855ee.log`](unittest-fixed-18855ee.log)。
- 上述 A/B 说明本地复现中的两个 unittest 异常分别由修正错误页数预期和对齐中文错误文案消除；它们不能证明目标 GitHub Actions 运行的官方首错。

## 上传、处理与下载验证

- 本轮 HEAD 的 `.github/workflows/ci.yml` 全部命令按原顺序在本地执行，95 项 unittest、所有 HTTP/浏览器冒烟和 CLI 检查均通过，记录在 [`ci-local-head-18855ee.log`](ci-local-head-18855ee.log)，末尾为 `EXIT_CODE=0`。
- 另一次本地失败复现 [`ci-local-complete.log`](ci-local-complete.log) 曾在页码浏览器冒烟中等候“已下载”状态超时；日志显示 `/api/number-pages` 返回 200 后又有预览请求。`pdfquay/static/app.js` 在下载开始时清除待执行预览并递增序号，使旧预览结果失效。随后完整 CI 命令链在 HEAD 全绿。请求顺序支持这一竞态解释，但不代表官方目标运行日志已证实该原因。
- 真实 Chromium 冒烟脚本通过网页上传本地四页 PDF、执行页码处理并下载结果。`browser-recovery/pypdf-verification.txt` 由 `pypdf` 核验下载 PDF 共 4 页，正文标记为 `PDFQUAY-NUMBER-PAGE-1` 至 `PDFQUAY-NUMBER-PAGE-4`，顺序正确，页脚编号为 37、38、39、40；截图、输入、下载件及完整浏览器日志均在 [`browser-recovery/`](browser-recovery/)。
- 冒烟脚本的**完整差异**保存在 [`smoke-pdf-add-page-numbers-full.diff`](smoke-pdf-add-page-numbers-full.diff)，并已逐字比对 `git diff 142d1a1..18855ee -- scripts/smoke_pdf_add_page_numbers.py`。原有 `assert_numbered_pdf`、实际浏览器下载/文件名断言、HTTP 状态与 PDF 类型断言、错误响应断言、源文件不变及服务退出断言均保留；新增 `pypdf` 页数、正文标记和页序核验，没有弱化既有断言。

## 完成状态

- 已完成：失败与修复版本的完整 unittest 对照；HEAD 上 workflow 全命令本地复跑；真实浏览器上传、处理、下载和 `pypdf` 页数/页序核验；完整 smoke diff 与原断言保留核对。
- 已完成：按要求强推证据提交到 `ai/auto-20261220-pdfquay-unittest-entry-recovery`，并用 `git ls-remote` 确认远端 ref 与本地 HEAD 一致。
- 尚未完成：取得目标运行 #93 的官方完整失败日志并确认官方首个失败用例；核验推送后的远端 CI 状态。workflow 只在推送到 `main` 或针对 `main` 的 pull request 上运行，所以工作分支直接推送本身不触发该 workflow；匿名 Actions API 列表请求返回 HTTP 403（rate limit），本机 `gh` 未认证，无法确认是否有相关 PR 运行。需有 GitHub 认证后补齐，本地全绿不能替代这些远端核验。
