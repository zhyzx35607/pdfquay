# 目标 CI 失败运行调查记录

- GitHub Actions 运行：#93，ID `50641614320`
- 目标运行 `head_sha`：`142d1a1290bcbf67023e3b3c754ff17304b82b63`
- 目标完整日志：未能在本轮环境取得。网页日志查看要求 GitHub 身份验证；先前未认证 API 请求受到 rate limit 限制，本轮 `gh run view` 也因未配置 `GH_TOKEN` 或 GitHub CLI 登录而退出（退出码 4）。因此不能确认该目标运行中的首个真实异常或失败用例，也不能把本地异常冒充为官方日志。
- 本地首轮完整命令链日志：`ci-local-complete.log`；本地最终完整命令链日志：`ci-local-final.log`。两者均以基线 `8051508aa51f1543113bad32d2977f0ad36efea2` 启动，使用 workflow 指定的 Python 3.11；最终日志记录 95 项 unittest 和所有后续 workflow 步骤通过。

## 本地复现与因果

- `ci-local-complete.log` 中首个本地产品异常来自 `python scripts/smoke_pdf_add_page_numbers.py`，不是 unittest：`exercise_web_download` 在 `page.wait_for_function` 等待页面状态包含“已下载”时抛出 `playwright._impl._errors.TimeoutError: Page.wait_for_function: Timeout 30000ms exceeded`。该轮 95 项 unittest 已全部通过。
- 同一日志中，页码下载请求 `/api/number-pages` 返回 200 后，仍出现预览请求 `/api/preview`。此前排队的预览定时器或旧请求可能在下载开始后更新共享状态，从而使“已下载”状态检查超时；这是基于请求顺序和前端状态流程的因果判断，不是目标官方日志确认的原因。
- `pdfquay/static/app.js` 在开始下载时取消待执行预览、递增预览序号，使旧预览响应失效。随后本地完整 workflow 顺序复跑中，95 项 unittest 与页码浏览器冒烟检查通过；最终完整 CI 命令链结果记录于 `ci-local-final.log`。
- 初次安装阶段的 `ci-local-apt-lock-failure.log` 是环境问题而非产品异常：Playwright 的 `install --with-deps chromium` 因 `/var/lib/apt/lists/lock` 被另一个 `apt-get` 进程占用而以 100 退出。锁释放后，最终复跑完成了相同依赖安装并通过所有 workflow 步骤。

## 浏览器下载核验

- 项目实际使用 Flask（不是 FastAPI）；新恢复脚本启动本机 Flask 应用和真实 Chromium 浏览器，上传本地生成的四页带标记 PDF，执行网页页码处理并下载结果。
- `browser-recovery/pypdf-verification.txt` 记录 `pypdf` 核验通过：4 页，正文标记顺序为 `PDFQUAY-NUMBER-PAGE-1` 至 `PDFQUAY-NUMBER-PAGE-4`，页脚编号依序为 37、38、39、40。
- 输入 PDF、下载产物、截图、浏览器日志与核验记录均保存在 `browser-recovery/`。

## 未完成检查

- 需要具备目标仓库的 GitHub 认证后，重新获取运行 #93 完整日志并记录首个真实失败用例；在此之前官方失败原因保持未确认。
- 需要在 GitHub 上观察本次提交推送后的 CI 运行，确认远端状态；本地全绿不能替代该检查。
