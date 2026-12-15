# Issue 与 PR 正式验收记录

核验日期：2026-12-15（UTC）。本文件供维护者回填对应 GitHub 线程；仓库内记录不等于线程评论已发布。

## 跟踪关系与验收结论

| Issue / PR | 公开状态与被核验版本 | 验收边界 |
| --- | --- | --- |
| [Issue #15](https://github.com/zhyzx35607/pdfquay/issues/15) / [PR #16](https://github.com/zhyzx35607/pdfquay/pull/16) | Issue 关闭原因为 `not planned`；PR 已关闭、未合并；PR head 为 `312d5d6ffaa7de14e5252ec3c7d87977359d49c9` | 要求真实上传、处理、下载，独立 `scripts/smoke_pdf_ci_recovery.sh`、截图和 PDF 回读；历史 PR 与本轮分支分别验收，不将关闭状态当作通过。 |
| [Issue #17](https://github.com/zhyzx35607/pdfquay/issues/17) / [PR #18](https://github.com/zhyzx35607/pdfquay/pull/18) | Issue 关闭原因为 `not planned`；PR 已关闭、未合并；PR head 为 `789a11ca90298faebe1f7ffd892f9103f78b4546` | 要求页码范围输入、预览及 ZIP 下载。当前分支没有该网页或 CLI 入口，不能以现有 `core.py` 范围函数和页码添加测试冒充 #17 验收通过。历史 PR 的独立测试结果也不表示功能已集成至本轮分支。 |

公开页面核验、`git fetch origin refs/pull/16/head` 和 `git fetch origin refs/pull/18/head` 相互核对版本；不使用其他 SHA 的绿灯代替当前 HEAD。

## 原始红灯与本机环境失败的区分

PR #16 的历史材料指向失败提交 `b07498a083706f30d88a451d0f7c82249f863d81`，以及 [Actions 运行 49253716119](https://github.com/zhyzx35607/pdfquay/actions/runs/49253716119)。本轮单独取出该提交，在隔离 Python 3.11 环境原样执行其工作流，以日志为准确认首个失败。

本机系统 Python 的 PEP 668 和缺少 Flask 属于另外的环境失败，不作为历史 Actions 红灯的已证实根因。远端完整作业日志未取得时，不将本地复现堆栈标成远端原始日志。

## 正式线程回填状态

当前 `gh auth status` 为未登录；匿名 REST 请求返回 HTTP 403、`x-ratelimit-remaining: 0`。SSH Git 权限不等于 Issue/PR 评论写权限。正式回填仍需有相应权限的维护者执行：

```bash
gh issue comment 15 --body-file acceptance/验收证据.md
gh pr comment 16 --body-file acceptance/验收证据.md
gh issue comment 17 --body-file acceptance/Issue与PR正式验收.md
gh pr comment 18 --body-file acceptance/Issue与PR正式验收.md
```

本轮未将“准备好回填材料”表述为“已发布正式验收评论”；发布、对应 SHA 的远端 CI 以及 #17 未集成结论均须独立记录。
