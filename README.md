# pdfquay

pdfquay 是一款在本机运行的 PDF 整理工具。你可以重组分别扫描的正反面页面、按指定顺序合并 PDF、抽取或整理页面、添加页码，也可以为长文档创建可点击的章节书签。网页服务和 API 在运行服务的机器上处理文件，命令行在运行命令的机器上处理文件。无需注册或上传到云端，导出时会生成新文件并保留原始文件。

## 功能亮点

- **章节书签：**读取 PDF 中已有的书签，可新增一级章节并编辑标题、页码、顺序或删除条目；导出为可点击的阅读器书签，不会插入正文目录页。
- **按章节书签拆分：**在“拆分 PDF”中按一级书签识别章节起点，显示原 PDF 页码范围；可勾选章节并将各章节分别导出为 PDF、打包成 ZIP。首个章节之前的页面会作为独立的“前置内容”项目。
- **PDF 元数据：**查看文档属性并选择需要修改的字段，导出带有新元数据的 PDF；原始文件不会被覆盖。
- **双面扫描重组：**将先扫描的全部正面页与随后扫描的背面页重新交错排列；可指定背面扫描顺序与正面相同或相反。
- **有序合并：**网页端可按文件顺序合并 PDF，并保留每个文件内部的原页序；需要交错单页时，也可使用页面级重排和输出页预览。HTTP API 支持跨文件页面级重排。
- **章节导航：**为每个书签指定目标页；点击书签可定位到对应页面预览，导出的 PDF 可在常见阅读器中通过书签跳转。
- **按页码抽取：**填写单页或页码范围，检查展开后的最终页序，按输出顺序逐页预览，再下载一个只含所选页面的新 PDF。
- **指定页面旋转：**按原 PDF 页码填写单页、升序范围或逗号组合，选择顺时针 90°、180° 或 270°，下载保留全部页面和原页序的新 PDF。
- **页面拆分：**分别指定多个页码范围，将每个范围导出为独立 PDF，并打包成 ZIP 下载；原始文件保持不变。
- **固定页数分卷：**指定每卷页数后，按原始顺序自动连续分卷并打包成 ZIP；最后一卷可以少于设定页数，原始文件保持不变。
- **页面整理：**拖动页面卡片调整顺序，旋转倒置页面，移除多余页面并撤回本次移除；卡片显示原页码和当前输出顺序，导出前可检查最终顺序。
- **A4 打印副本：**将 PDF 页面按可见 CropBox 内容（含页面旋转）等比例居中适配 A4 纵向或横向纸张，不裁切内容、不改变页序，并保留文字与矢量内容；另存为新文件，不覆盖原件。
- **页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”；可设置起始编号并跳过封面。
- **页面预览：**切换页面查看实际效果，再下载处理后的 PDF。
- **本机处理：**网页服务默认只监听本机地址；网页/API 上传内容在服务所在机器处理，不会发送到云端。每次请求中上传的文件内容合计上限为 50 MiB。

## 安装与启动

需要 Python 3.10 或更新版本。在项目目录中创建虚拟环境并安装项目时，会一并安装 Flask、PyMuPDF 和 pypdf。

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
python3 -m venv "$TMPDIR/pdfquay-venv"
source "$TMPDIR/pdfquay-venv/bin/activate"
python -m pip install --upgrade pip
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

安装完成后，继续参阅“快速开始”启动网页工具。

## 快速开始

已安装项目并激活上述虚拟环境后，运行一条命令即可启动本机网页工具：

```bash
pdfquay serve --host 127.0.0.1 --port 8000
```

也可以使用 Python 模块入口启动：

```bash
python -m pdfquay serve --host 127.0.0.1 --port 8000
```

然后打开 <http://127.0.0.1:8000>。

## 按顺序合并多个 PDF

### 网页合并：只调整文件顺序

1. 启动服务后，在浏览器中打开本机地址并选择“合并 PDF”。
2. 选择或拖入至少两个 PDF；本次选择的文件总大小不得超过 50 MiB。文件会按选择或拖入的顺序加入列表，列表中显示各文件的页数。
3. 在文件列表中使用 ↑（上移文件）和 ↓（下移文件）调整整个文件的顺序；也可使用 ×（移除文件）移除整个文件。
4. 点击“下载合并后的 PDF”。结果按文件列表顺序连接各 PDF，并保留每份 PDF 内部的页面顺序；此流程不交错、单独移动或删除页面。

合并会生成新 PDF，不覆盖原始文件。网页上传由运行 pdfquay 服务的机器处理，不会发送到云端。可在 [`examples/pdf_merge/README.md`](examples/pdf_merge/README.md) 生成不含真实数据的演示文件并验证文件顺序。

例如，`第一份.pdf` 有 A1、A2 两页，`第二份.pdf` 有 B1、B2 两页，要按文件顺序输出 **B1、B2、A1、A2**：

1. 依次选择第一份和第二份 PDF，文件列表默认是第一份、第二份。
2. 将第二份 PDF 上移，文件列表变成第二份、第一份。
3. 下载后，四页结果保留两份源文件内部的原页序：B1、B2、A1、A2。

### 页面级重排：交错单页的独立选项

当目标是 **B1、A1、B2、A2、B3** 这样的跨文件交错页序，而非整份文件前后排列时，使用页面级重排。网页的“输出页面顺序”列表允许拖动页面卡片或使用上移、下移按钮调整任意页面；页面不能单独移除或重复，输出始终包含所选文件的全部页面，每页恰好一次。点击页面卡片可在预览区检查输出页，点击“恢复默认顺序”会恢复当前文件顺序和各文件原页序。可使用 [`examples/merge_reorder/README.md`](examples/merge_reorder/README.md) 生成页数不同的合成 PDF，并验证真实下载文件中的页面标记顺序。

例如，第一份 PDF 有 A1、A2 两页，第二份 PDF 有 B1、B2、B3 三页。默认页序为 A1、A2、B1、B2、B3；将第二份文件上移后，页序为 B1、B2、B3、A1、A2。再把页面列表调整为 B1、A1、B2、A2、B3，即可得到跨文件交错的输出。页面级排序也可通过下方 HTTP API 的 `order` 字段指定。

### HTTP 接口

合并接口使用 `POST` 和 `multipart/form-data`。上传至少两个 PDF，并对每个文件重复提交 `files` 字段。未提供页序映射时，按 `files` 字段在请求中出现的顺序依次合并，并保留各文件原页序；如需交错或调整单个文件内的页面顺序，使用下文的 `order` 字段。

| 路径 | 成功响应 |
| --- | --- |
| `/api/merge/info` | JSON 对象，`files` 按上传顺序列出每个文件的 `name` 和 `page_count`，`total_pages` 是总页数 |
| `/api/merge/download` | 一个新 PDF（`application/pdf`），以附件形式下载，文件名为 `已合并_合并文档.pdf` |
| `/api/merge/preview` | PNG 图片（`image/png`）；响应头 `X-Page` 表示从 1 开始的输出页序号 |

下载和预览接口都可选接收 `order` 字段，用 JSON 数组指定输出页序。数组中的每项须包含 `file_index`（按上传顺序从 0 开始的文件索引）和 `page`（该文件中从 1 开始的原页码）。映射必须覆盖所有上传 PDF 页面且每页恰好一次；省略 `order` 时仍按文件上传顺序和各文件原页序合并。`/api/merge/preview` 还可选接收 `page` 字段，指定要预览的输出页码（从 1 开始，默认为 1）；`/api/merge/info` 的响应不受 `order` 影响。

可以先查询文件信息。

```bash
curl -f -X POST http://127.0.0.1:8000/api/merge/info \
  -F 'files=@第一份.pdf' \
  -F 'files=@第二份.pdf' \
  -F 'files=@第三份.pdf'
```

响应示例如下。

```json
{
  "files": [
    { "name": "第一份.pdf", "page_count": 3 },
    { "name": "第二份.pdf", "page_count": 5 },
    { "name": "第三份.pdf", "page_count": 2 }
  ],
  "total_pages": 10
}
```

按相同顺序下载合并结果。

```bash
curl -f -X POST http://127.0.0.1:8000/api/merge/download \
  -F 'files=@第一份.pdf' \
  -F 'files=@第二份.pdf' \
  -F 'files=@第三份.pdf' \
  -o 合并结果.pdf
```

下面另用两份各含两页的 PDF，对应上方的交错示例，输出 B1、A1、B2、A2。预览接口使用同一映射，`page=2` 表示预览最终输出的第 2 页，即第一份 PDF 的原第 1 页（A1）：

```bash
order='[{"file_index":1,"page":1},{"file_index":0,"page":1},{"file_index":1,"page":2},{"file_index":0,"page":2}]'

curl -f -X POST http://127.0.0.1:8000/api/merge/preview \
  -F 'files=@第一份.pdf' \
  -F 'files=@第二份.pdf' \
  -F "order=$order" \
  -F 'page=2' \
  -o preview.png

curl -f -X POST http://127.0.0.1:8000/api/merge/download \
  -F 'files=@第一份.pdf' \
  -F 'files=@第二份.pdf' \
  -F "order=$order" \
  -o 重排合并结果.pdf
```

请为 `curl -o` 指定不同于任何输入文件的路径，避免下载工具覆盖本地文件。缺少文件、只上传一个文件、文件损坏或加密，以及单个文件或合并文件总大小超过 50 MiB 时，接口返回 HTTP 400 和包含中文 `error` 字段的 JSON。只有整个 HTTP 请求体超过服务器硬限制时才返回 HTTP 413。网页/API 由服务所在机器处理上传内容，合并文件不会发送到云端。

### 本地复验

#### 页级排序：真实浏览器检查

先按“安装与启动”在 `$TMPDIR` 下创建并启用虚拟环境，安装项目依赖。页级排序检查还需要 Playwright Python 包，以及运行环境中预装、与 Playwright 兼容的 Chromium；检查脚本不会下载或安装浏览器，找不到兼容版本时会失败。

在仓库根目录、已激活的虚拟环境中运行：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
export PIP_CACHE_DIR="$TMPDIR/pdfquay-pip-cache"
export PYTHONDONTWRITEBYTECODE=1
python -m pip install playwright
python scripts/smoke_pdfquay_merge_reorder.py
```

上述命令将依赖下载缓存放在 `$TMPDIR`，并禁用 Python 字节码写入，避免在仓库内生成缓存。

脚本自行在本机临时端口启动服务，生成一份两页 PDF 和一份三页 PDF。检查通过真实浏览器上传 PDF、调整文件与页面顺序、预览输出页并下载，再核对五页结果依次为 B1、A1、B2、A2、B3。脚本同时验证原始文件哈希和服务临时文件清理，并检查浏览器脚本错误和 HTTP 5xx 响应。

成功时输出：

```text
PDFQuay 真实浏览器合并冒烟测试通过：A 为 2 页、B 为 3 页，输出 B-1、A-1、B-2、A-2、B-3。
```

#### 文件级顺序：HTTP 检查

原有 HTTP 检查仍可单独运行：

```bash
python scripts/smoke_ordered_pdf_merge.py
```

此脚本不需要 Playwright 或浏览器，也会自行启动临时服务。它使用 A、B、C 三个单页样例，验证 C、A、B 的文件合并顺序、中文错误响应及原始文件不变；它不替代上面的真实浏览器页级排序检查。

#### 文件级顺序：真实浏览器检查

在已安装项目依赖的虚拟环境中，安装 Playwright Python 包，并复用运行环境中已有、与 Playwright 兼容的 Chromium。脚本不会下载或安装浏览器。设置临时目录后，从仓库根目录运行：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
export PIP_CACHE_DIR="$TMPDIR/pdfquay-pip-cache"
export PYTHONDONTWRITEBYTECODE=1
export PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright
python -m pip install playwright
python scripts/smoke_pdfquay_merge_order.py
```

检查会启动正式本机网页服务，用真实浏览器上传三个本地生成的 PDF，拖动并用按钮调整文件顺序、下载完整结果，再移除一个文件并再次下载。脚本使用 `pypdf` 重新读取两个下载文件，核对逐页标记、总页数、页面尺寸和旋转角度；也会确认被移除文件的页面没有出现在结果中、源 PDF 的 SHA-256 未变化、没有浏览器脚本错误或 HTTP 错误，并且服务临时目录已清理。截图、输入与下载 PDF、服务日志和 `verification.json` 保存在 `$TMPDIR` 下的 `pdfquay-merge-upload-order-*` 目录中；运行结束时会打印实际证据目录。

需要可重复的本地演示输入时，可按 [`examples/pdf_merge/README.md`](examples/pdf_merge/README.md) 生成脱敏样例；冒烟脚本本身也会在证据目录中生成带唯一标记的测试文件，不依赖真实材料。

批量下载合并结果可运行以下冒烟检查：

```bash
python scripts/smoke_pdfquay_batch_merge.py
```

此脚本不需要 Playwright 或浏览器，会自行启动临时服务，使用重复的 `files` 字段上传 B、A 两个多页 PDF，验证下载响应、文件级页面顺序、下载文件名、原始文件不变及服务临时文件已清理。

## 重组双面扫描 PDF

将正面和背面扫描件分别保存为两个 PDF，在“双面扫描重组”工具中分别上传。页面会根据两份 PDF 的页数生成完整的输出页序，确认后下载重组后的新 PDF。正面和背面 PDF 都须至少有一页，正面页数须与背面相同，或恰好多 1 页。其他页数差异会被拒绝，原始文件不会被修改。

### 网页界面文案

工具栏中的入口名称是“**双面扫描重组**”。选中后，页面标题显示“**重组双面扫描 PDF**”，说明文字为“**分别选择正面和背面扫描件，按扫描顺序交错合并**”。上传区域的标签是“**正面 PDF 文件**”和“**背面 PDF 文件**”。

根据背面文件的实际扫描顺序，使用“**背面页序倒序（从最后一页开始）**”复选框。未选择两份文件时，页面提示“**选择正面和背面 PDF 后显示页数与输出顺序。**”。选择完成后，摘要会显示类似“**正面 3 页 · 背面 3 页 · 输出 6 页**”，下方列表会以“**第 1 页：正面扫描.pdf · 来源第 1 页**”这样的格式列出每个输出页面。确认后点击“**下载重组后的 PDF**”。

### 普通背面顺序

三张纸的正面 PDF 页面依次为“正1、正2、正3”，背面 PDF 页面也依次为“反1、反2、反3”。按以下步骤操作：

1. 选择“双面扫描重组”，上传正面 PDF 和背面 PDF。
2. 保持“背面页序倒序（从最后一页开始）”不选中，因为背面文件已经按正面顺序排列。
3. 检查页面显示“正面 3 页 · 背面 3 页 · 输出 6 页”，并确认列表顺序为“正1、反1、正2、反2、正3、反3”。
4. 点击“下载重组后的 PDF”。

### 逆序背面

三张纸的正面 PDF 页面依次为“正1、正2、正3”，背面 PDF 页面为“反3、反2、反1”。上传文件后选中“背面页序倒序（从最后一页开始）”，页面会从背面文件末页开始读取，输出仍为“正1、反1、正2、反2、正3、反3”。下载前检查输出页序列表，再点击“下载重组后的 PDF”。

### 奇数页文档

五页文档可以由 3 页正面和 2 页背面组成。正面 PDF 页面为“正1、正2、正3”，背面 PDF 页面按普通顺序为“反1、反2”。上传两份文件后不要勾选倒序选项，页面摘要应显示“正面 3 页 · 背面 2 页 · 输出 5 页”，输出页序为“正1、反1、正2、反2、正3”。如果这两页背面在文件中是“反2、反1”，则勾选倒序选项，输出页序仍为“正1、反1、正2、反2、正3”。最后一张纸没有背面页时，正面末页会直接成为输出末页。

首次使用时，在仓库根目录安装依赖并启动网页服务：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
python3 -m venv "$TMPDIR/pdfquay-venv"
source "$TMPDIR/pdfquay-venv/bin/activate"
python -m pip install --upgrade pip
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>，选择“双面扫描重组”，分别上传正面 PDF 和背面 PDF，再根据背面 PDF 的实际扫描顺序勾选或不勾选“背面页序倒序（从最后一页开始）”。若只需验证功能，可在已激活的虚拟环境中从仓库根目录运行冒烟检查；脚本会自行启动临时网页服务，无需先运行 `pdfquay serve`：

```bash
python -m pip install playwright
python scripts/smoke_duplex_scan_interleave.py
```

冒烟检查只复用运行环境中已预装且兼容的 Chromium，不会下载或安装浏览器；如果找不到兼容版本，检查会失败。

也可复用现有“双面扫描重组”网页入口，运行新增的专项真实浏览器验收：

```bash
python scripts/smoke_duplex_scan_merge.py
```

该验收覆盖 2+2 正序、倒序切换、3+2 尾页保留、非法页数和源字节核验。证据保存在 `$TMPDIR` 下新建的临时目录，包含 `server.log`、`browser.log`、`results.json` 和页面截图；临时扫描件与下载 PDF 也仅保存在该目录中。

## 按页码范围抽取页面

### 网页预览与导出

按上方“安装与启动”安装项目并运行 `pdfquay serve --host 127.0.0.1 --port 8000`；此功能沿用项目服务，不需要单独的启动流程。`examples/page_extract/` 提供生成脚本和说明，不直接存放 PDF。先在仓库根目录生成带有 `PAGE-1` 至 `PAGE-5` 标识的脱敏示例到 `$TMPDIR`：

```bash
export TMPDIR="${TMPDIR:-/tmp}"
python examples/page_extract/generate_sample.py "$TMPDIR/page_extract_sample.pdf"
```

然后在浏览器打开本机地址，选择“提取页面”，上传 `$TMPDIR/page_extract_sample.pdf`。

在“页码范围”中依次试用以下输入，每次都检查“导出顺序”、按输出顺序逐页预览，再点击“下载提取后的 PDF”：

- 输入 `1,3-5`：导出 4 页，原页序为 `1,3,4,5`。
- 输入 `4,1-2`：导出 3 页，原页序为 `4,1,2`。

页码从 1 开始，范围包含首尾页；单页和范围可用逗号组合，填写顺序就是输出顺序，范围内部按从小到大展开。预览序号对应新 PDF 的输出位置；下载会生成一个新 PDF，不会覆盖原文件。输入格式、范围或页码无效时，页面会显示中文错误提示。

每个项目只能是正整数页码或升序范围，例如 `7` 或 `3-5`。空范围、页码 `0`、倒序范围（如 `4-2`）、无效格式和超出原文件总页数的页码会被拒绝。

### 本地复验

按“安装与启动”完成项目安装并启用虚拟环境后，在仓库根目录安装 Playwright Python 包，再运行网页专项冒烟检查：

```bash
python -m pip install playwright
export PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright
python scripts/smoke_pdfquay_page_extract.py
```

检查必须复用 `/root/.cache/ms-playwright` 中预装且兼容的 Chromium，不得下载或安装浏览器；找不到兼容版本时检查会失败。脚本自行启动临时本机服务，无需另行运行 `pdfquay serve`，并使用本地带标识的五页样例验证真实网页中的页序、预览和下载流程。证据保存在 `$TMPDIR` 下新建的 `pdfquay-extract-selected-pages-*` 目录中（未设置 `TMPDIR` 时使用系统临时目录），包含截图、输入与下载 PDF、服务和浏览器日志以及 `verification.json`。如需选择证据根目录，在运行前设置 `TMPDIR`；最终路径以终端输出的 `Evidence directory` 为准。

### HTTP 接口

以下接口均使用 `POST` 和 `multipart/form-data`，每次请求都要上传 `file`，并通过 `ranges` 传入页码范围；兼容字段 `pages` 也可用于传入相同的范围字符串。预览和下载使用同一份范围设置。

| 路径 | 成功响应 |
| --- | --- |
| `/api/extract/info` | JSON：`page_count` 为原 PDF 总页数，`pages` 为从 1 开始、按用户顺序展开后的原页码列表 |
| `/api/extract/preview` | PNG 图片（`image/png`）；响应头 `X-Page` 表示从 1 开始的输出页序号 |
| `/api/extract/download` | 一个新 PDF（`application/pdf`），以附件形式下载 |
| `/api/extract-pages` | 下载接口的兼容别名，同样返回一个新 PDF |

先启动本机服务，并准备至少有 12 页的 `input.pdf`。检查原始页数和最终页序：

```bash
curl -f -X POST http://127.0.0.1:8000/api/extract/info \
  -F 'file=@input.pdf' \
  -F 'ranges=2-4,7,10-12'
```

若原文件正好有 12 页，响应内容为：

```json
{"page_count":12,"pages":[2,3,4,7,10,11,12]}
```

预览输出第 4 页（即原第 7 页），然后下载完整的 7 页结果：

```bash
curl -f -X POST http://127.0.0.1:8000/api/extract/preview \
  -F 'file=@input.pdf' \
  -F 'ranges=2-4,7,10-12' \
  -F 'page=4' \
  -o preview.png

curl -f -X POST http://127.0.0.1:8000/api/extract/download \
  -F 'file=@input.pdf' \
  -F 'ranges=2-4,7,10-12' \
  -o extracted.pdf
```

兼容下载路径和 `pages` 字段的用法如下。`7,2-4` 会导出按原第 7、2、3、4 页排列的一个 PDF：

```bash
curl -f -X POST http://127.0.0.1:8000/api/extract-pages \
  -F 'file=@input.pdf' \
  -F 'pages=7,2-4' \
  -o extracted-reordered.pdf
```

范围格式错误、原页码越界或预览输出序号越界时，接口返回 HTTP 400 和包含中文 `error` 字段的 JSON；上传超过限制时返回 HTTP 413。请为 `curl -o` 选择不同于输入文件的新路径，避免由命令行下载工具覆盖本地文件。

### 命令行

按输入顺序抽取页面并保存为新 PDF：

```bash
pdfquay extract-pages input.pdf --pages "2-4,7,10-12" -o extracted.pdf
```

`--pages` 使用与网页工具相同的单页和升序范围格式，重复页会保留；输出路径必须尚不存在。

## 指定页面旋转

### 网页旋转与扫描校正

1. 启动本机服务（见“安装与启动”），在浏览器打开 <http://127.0.0.1:8000>，选择“旋转页面”并上传 PDF。
2. 对照原 PDF 的页面预览，在“页码范围”中填写单页 `2`、升序范围 `3-5` 或组合 `1,3-5`。原页码从 1 开始，范围包含首尾页，多个项目用英文逗号分隔。格式有误、页码越界或重复指定时，按输入框旁的中文提示修正。
3. 选择顺时针 90°、180° 或 270°，核对界面汇总的页数和角度，再点击“下载旋转后的 PDF”。

选中页面的输出角度为已有旋转角度加上所选角度后对 360° 取余。工具按原页序导出完整 PDF，保留源文件。上传 `扫描页示例.pdf` 时，浏览器建议将新文件保存为 `已旋转_扫描页示例.pdf`。

### 本地复验

按“安装与启动”安装项目并激活虚拟环境，安装 Playwright Python 包，并确保环境已有兼容 Chromium，然后在仓库根目录运行以下命令。脚本自行启动临时本机服务并复用该浏览器。若浏览器缓存位于自定义目录，可用 `PLAYWRIGHT_BROWSERS_PATH` 指定路径。

```bash
python -m pip install playwright
python scripts/smoke_pdfquay_rotate_pages.py
```

检查会在真实 Chromium 中上传中文文件名的五页样例，验证越界页码提示及下载禁用状态，并实际下载单页旋转和 `1,3-5` 分别顺时针旋转 90°、180°、270° 的结果。检查核对中文下载名、输出页数、逐页文字标记、旋转值及源文件 SHA-256。截图、日志、输入与下载 PDF 和 `verification.json` 默认保存在系统临时目录下的 `pdfquay-rotate-pages-*` 中，也可用 `PDFQUAY_SMOKE_EVIDENCE_DIR` 指定证据目录。

手动复验时，在仓库根目录生成样例到“安装与启动”中设置的 `$TMPDIR`。

```bash
python examples/page_rotation/generate_sample.py "$TMPDIR/扫描页示例.pdf"
```

上传生成的文件，填写 `1,3-5` 后，界面应显示选中 4 页。原 PDF 的逐页旋转角度为 `[0°, 90°, 0°, 90°, 0°]`。对同一份原 PDF 分别选择三个角度，下载结果应保留五页及原页序，并具有下表中的旋转角度。

| 所选顺时针角度 | 输出第 1 至第 5 页的旋转角度 |
| --- | --- |
| 90° | 90°、90°、90°、180°、90° |
| 180° | 180°、90°、180°、270°、180° |
| 270° | 270°、90°、270°、0°、270° |

### HTTP 接口

向 `/api/rotate/download` 发送 `POST` 和 `multipart/form-data` 请求，上传 `file`，并提供 `ranges` 与 `angle`：

- `ranges` 使用从 1 开始的原 PDF 页码，可用逗号分隔单页和升序范围，例如 `2,4-6`。范围包含首尾页，不能倒序或重复指定页面。
- 旋转全部页面时，范围填写 `1-总页数`；例如 12 页 PDF 使用 `1-12`。
- `angle` 仅支持顺时针 `90`、`180` 或 `270` 度。

例如，将 `input.pdf` 的第 2、4、5、6 页顺时针旋转 90 度：

```bash
curl -f -X POST http://127.0.0.1:8000/api/rotate/download \
  -F 'file=@input.pdf' \
  -F 'ranges=2,4-6' \
  -F 'angle=90' \
  -o rotated.pdf
```

接口直接返回一个新的完整 PDF（`application/pdf`）作为附件下载，文件名以“已旋转_”开头。指定页面会按所选角度旋转，其他页面及原有页面顺序保持不变；原始文件不会被修改。范围或角度无效时返回 HTTP 400 和包含中文 `error` 字段的 JSON；上传超过限制时返回 HTTP 413。请为 `curl -o` 选择不同于输入文件的新路径，避免下载工具覆盖本地文件。

## 按页码范围拆分 PDF

### 网页拆分

1. 启动服务后，在浏览器中打开本机地址，选择“拆分 PDF”并上传 PDF，再选择“手动输入范围”。
2. 每行填写一个要生成的 PDF 的页码范围，点击“添加拆分范围”可增加一行。页码从 `1` 开始，范围包含首尾页；可填写单页、升序范围或混合列表，例如 `2`、`1-3` 或 `1,3-4`，其中 `1,3-4` 表示将原第 1、3、4 页放入同一个 PDF。
3. 点击范围旁的“移除”可删除该范围；使用右侧的左右箭头逐页预览拆分结果。
4. 确认后点击“下载拆分文件 ZIP”下载压缩包。每行范围对应其中一个独立 PDF；拆分过程不会覆盖或修改原始 PDF。

### 本地冒烟验证

在仓库根目录安装项目依赖后运行：

```bash
python scripts/smoke_pdf_split_ranges.py
```

脚本会生成带有页码标记的本地 PDF，自行启动临时网页服务并通过 HTTP 上传，再下载 ZIP。检查会核对每个 PDF 的页数和页面标记、错误范围响应，以及源 PDF 未被修改；无需单独启动服务或安装浏览器。

### HTTP 接口

使用 `POST` 和 `multipart/form-data` 请求 `/api/split/download`，每次请求上传 `file`，并为每个输出 PDF 重复提交一个 `ranges` 字段。页码从 `1` 开始，范围包含首尾页；每个字段可填写一个单页或逗号分隔的页码及升序范围，例如 `1-3` 或 `1,3-4`。接口返回 `application/zip` 压缩包，其中每个 `ranges` 字段对应一个 PDF。

例如，将 `input.pdf` 的第 1–3、4–7、8–10 页分别拆分为三个 PDF：

```bash
curl -f -X POST http://127.0.0.1:8000/api/split/download \
  -F 'file=@input.pdf' \
  -F 'ranges=1-3' \
  -F 'ranges=4-7' \
  -F 'ranges=8-10' \
  -o split.zip
```

范围格式错误、倒序范围、页码小于 `1`、超出 PDF 总页数或未提供 `ranges` 时，接口返回 HTTP 400 和包含明确中文错误信息的 `error` 字段 JSON。ZIP 中的 PDF 是新文件，原始上传文件保持不变。

## 按固定页数批量分卷 PDF

### 本机启动

在仓库根目录安装依赖并启动本机网页服务：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
python3 -m venv "$TMPDIR/pdfquay-venv"
source "$TMPDIR/pdfquay-venv/bin/activate"
python -m pip install --upgrade pip
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。服务默认只监听本机，上传的 PDF 在运行服务的机器上处理。

### 网页分卷

1. 在工具栏选择“拆分 PDF”，再选择“按页数分卷”并上传一个 PDF。页面会读取原文件的总页数。
2. 在“每卷页数”中填写一个正整数。这个数字固定应用于每一卷，页面会按原始页序从第 1 页开始连续划分，不会跳页、重排或重复页面。
3. 检查预览中的分卷数量和页码范围，然后点击“下载拆分文件 ZIP”。每一卷会作为独立 PDF 放入 ZIP，原始 PDF 不会被覆盖或修改。

例如，7 页 PDF 设置“每卷 3 页”时，会生成 3 个分卷，范围和示例文件名如下：

| 分卷 | 原页码范围 | ZIP 内示例文件名 |
| --- | --- | --- |
| 第 1 卷 | `1-3` | `lecture_01_1-3.pdf` |
| 第 2 卷 | `4-6` | `lecture_02_4-6.pdf` |
| 第 3 卷（最后一卷） | `7` | `lecture_03_7-7.pdf` |

文件名会沿用上传文件的基础名称并按卷号顺序标注原始页码范围；上表假设上传文件名为 `lecture.pdf`。最后一卷允许是少于“每卷页数”的部分卷：7 页按 3 页分卷时最后一卷只有第 7 页，不会为了凑满 3 页而丢页、补页或报错。若“每卷页数”大于原 PDF 总页数，则仅生成一个分卷，范围为 `1-总页数`；例如 7 页设置为 10 页时，只有一个包含第 1–7 页的 PDF。

“每卷页数”不能为空，必须是大于或等于 `1` 的整数；`0`、负数、小数、文字或其他无效输入会显示中文错误，不能下载结果。上传的文件仍须是可读取且未加密的 PDF，并遵守网页/API 的 50 MiB 单次请求限制。

### 冒烟检查

先按上方步骤安装项目依赖，再在已激活的虚拟环境中安装 Playwright Python 包；运行环境还须已有兼容的 Chromium。脚本会自动启动临时本机服务并通过真实浏览器上传本地生成的 PDF 样例，无需先手动启动服务；脚本不会下载或安装浏览器。从仓库根目录运行：

```bash
python -m pip install playwright
python scripts/smoke_pdf_batch_split.py
```

## 给长 PDF 添加章节书签

1. 在浏览器中打开 pdfquay，选择“章节书签”工具并上传 PDF。页面会显示 PDF 总页数，已有书签会显示在章节列表中。
2. 先在预览中定位到章节起始页，再点击“新增一级书签”，填写章节标题和起始页。页码按原 PDF 从第 1 页开始，须在第 1 页到总页数之间。比如一份 8 页 PDF 可填写“第一章 绪论”／第 1 页、“第二章 方法”／第 4 页、“第三章 结果”／第 7 页。
3. 按填写顺序添加或删除一级章节。点击列表中的书签可跳到相应页面预览；修改目标页后可再次检查位置。上传时已有书签会显示在列表中，可按需保留或编辑。
4. 点击“下载带章节书签的 PDF”。导出的章节导航显示在 PDF 阅读器的书签栏中，点击书签即可跳转；不会在正文中插入目录页，也不会覆盖原始 PDF。

章节条目按列表顺序写入，页码从 1 开始；空标题、越界页码和空目录都会显示中文提示。当前操作用于添加一级章节书签，不会自动识别目录，也不会改变正文内容、页面顺序或旋转状态。下载会生成独立 PDF，不覆盖源文件。常见错误还包括文件类型或 50 MiB 大小限制，以及 PDF 无法读取或需要密码；修正填写内容，或先选择有效且未加密的 PDF 后再试。

## 按章节书签拆分 PDF

此功能根据 PDF 中已有的一级书签拆分，不会通过正文目录文字自动识别章节。一级书签的目标页是原 PDF 的物理页码：每章从自己的起始页开始，到下一个一级书签起始页的前一页结束；最后一章延伸至 PDF 末页。若首个一级书签不在第 1 页，之前的页面会作为独立的“前置内容”项目列出。例如，10 页 PDF 的一级书签位于第 3 页和第 7 页时，拆分项目依次为前置内容 `1-2`、第一章 `3-6` 和第二章 `7-10`。每个项目显示标题、页码范围和页数，二级书签不会另行拆成文件。

### 本地启动与生成样例

先按“安装与启动”完成依赖安装，在仓库根目录启动本机网页服务：

```bash
pdfquay serve --host 127.0.0.1 --port 8000
```

在另一个终端中把合成样例生成到仓库外。它有 12 页，三个一级章节书签分别从物理第 3、7、9 页开始，并含有不单独拆分的二级书签。预期范围是前置内容 `1-2`、第一章 `3-6`、第二章 `7-8` 和第三章 `9-12`：

```bash
python examples/bookmark_chapters/generate_sample.py "${TMPDIR:?请先将 TMPDIR 指向仓库外的临时目录}/bookmark_chapters_sample.pdf"
```

样例生成脚本会拒绝写入仓库内路径或覆盖已有文件。物理页码按 PDF 页面顺序从第一页计数，并不一定等于页面上印刷的页码。拆分只使用一级书签；嵌套书签不会独立生成拆分项目。没有可用一级书签时无法按章节拆分；上传内容上限为 50 MiB，处理在本机完成。

### 网页操作

1. 打开 <http://127.0.0.1:8000>，选择“拆分 PDF”，再选择“按一级书签拆分”。
2. 上传 `bookmark_chapters_sample.pdf`，等待章节列表显示目标页和范围；示例应列出“前置内容”第 1–2 页、“第一章 绪论”第 3–6 页、“第二章 方法”第 7–8 页和“第三章 结论”第 9–12 页。
3. 默认会选中所有可拆分项目。可取消不需要的项目；至少保留一个勾选项后，点击“下载拆分文件 ZIP”。
4. 解压下载的 ZIP，每个选中的章节或前置内容对应一个独立 PDF。原始文件不会被覆盖或修改。

### HTTP 接口

预览和下载均使用 `POST` 与 `multipart/form-data`。`/api/split/bookmarks/preview` 接收 `file` 并返回可拆分项目及其范围；`/api/split/bookmarks/download` 接收同一个 `file` 和一个或多个重复的 `item_ids` 字段，返回 ZIP。可先查看样例的拆分项目，再下载前置内容和三个章节：

```bash
curl -f -X POST http://127.0.0.1:8000/api/split/bookmarks/preview \
  -F "file=@${TMPDIR:?请先将 TMPDIR 指向仓库外的临时目录}/bookmark_chapters_sample.pdf" \
  -o 章节拆分预览.json

curl -f -X POST http://127.0.0.1:8000/api/split/bookmarks/download \
  -F "file=@${TMPDIR:?请先将 TMPDIR 指向仓库外的临时目录}/bookmark_chapters_sample.pdf" \
  -F 'item_ids=preface' \
  -F 'item_ids=chapter-1' \
  -F 'item_ids=chapter-2' \
  -F 'item_ids=chapter-3' \
  -o 章节拆分.zip
```

预览响应会返回每个项目的 `id`、标题、起止页和页数；下载时按预览得到的 `item_ids` 选择项目，不需要拆分前置内容时可省略 `preface`。没有一级书签、书签目标页无法解析或顺序倒退时，接口返回错误且网页不能下载；无效输入、损坏或加密 PDF 也会显示中文错误。网页/API 单次请求的上传内容合计上限为 50 MiB。

### 冒烟检查

在支持本地启动参数的环境中，从仓库根目录运行章节拆分冒烟检查：

```bash
python scripts/smoke_pdfquay_bookmark_chapters.py --launch
```

此命令用于本地验证章节拆分流程；完整 CI 中现有的 `scripts/smoke_bookmark_chapter_split.py` 和 `scripts/smoke_bookmark_chapter_zip.py` 检查仍保留。

## 查看和编辑 PDF 元数据

1. 在浏览器中打开 pdfquay，选择“PDF 元数据”工具并上传 PDF。读取完成后，页面会显示文件中已有的文档属性。
2. 检查元数据字段，勾选需要修改的字段并填写新值；未选择的字段保持原样。可按需修改标题、作者、主题、关键词等文档信息。
3. 确认所选字段和值后，点击“下载已编辑元数据的 PDF”。下载会生成一个新的 PDF，不会覆盖上传的原始文件。

必须先选择文件才能读取或编辑。未选择文件、文件不是 PDF、文件损坏或加密时，页面会显示中文错误提示且不能导出；单次上传总量不得超过 50 MiB。修改时须至少选择一个字段，并为所选字段提供有效内容；无效或空的修改内容会被拒绝，修正后再下载。

## 在网页中整理页面

1. 在浏览器中打开 pdfquay，选择“页面整理”工具并上传 PDF。
2. 拖动页面卡片或使用上下箭头调整顺序。卡片会同时标出原页码和输出顺序，旋转按钮可按 90 度递增顺时针旋转页面，移除按钮可排除多余页面。
3. 如需恢复已移除的页面，使用“撤回移除”恢复最近一次移除的页面。至少保留一页，确认页面顺序后检查导出前列表，再下载整理后的 PDF。

整理结果会下载为新 PDF，原始文件不会被覆盖。页面顺序按原 PDF 页码识别；没有放入最终顺序的页面不会导出。

## 生成 A4 打印副本

当原 PDF 页面尺寸不统一、需要按常见 A4 纸张打印，或希望预先检查页面在纸张上的留白与方向时，可生成 A4 打印副本。每页可选择 A4 纵向或横向；内容会按 PDF 页面当前可见的 CropBox 区域计算，并考虑页面已有旋转，再等比例缩放、居中放入纸张，不裁切内容、不改变页面顺序，并保留文字和矢量内容。处理会导出新 PDF，不会覆盖原始文件。受密码保护的 PDF 不会被自动解密，需先提供可读取的未加密文件。

网页操作：

1. 在浏览器中打开 pdfquay，选择“A4 打印副本”工具并上传 PDF。
2. 选择 A4 纵向或横向；页面预览显示原 PDF 内容，导出后可检查打印副本的适配效果与留白。
3. 确认设置后点击下载；下载的是新的 A4 PDF，原始文件保持不变。

### 本地复验

在已安装项目依赖的虚拟环境中，从仓库根目录运行以下验收命令。检查需要 Playwright Python 包及运行环境中已有、与 Playwright 兼容的 Chromium；脚本复用现有浏览器，不会下载或安装 Chromium。临时文件、浏览器输出和验收证据保存在 `$TMPDIR` 下新建的目录中；如需指定位置，可先设置 `TMPDIR`。

```bash
python -m pip install playwright
python scripts/smoke_a4_print_copy.py
```

## 通过网页添加页码

1. 按上方命令启动服务，在浏览器中打开本机地址，然后选择“给 PDF 加上页码”工具。
2. 点击“浏览文件”选择 PDF，或将文件拖放到上传区域。文件载入后会显示页数和页面预览。
3. 选择页脚位置（左侧、居中或右侧）和数字格式（单页编号，或“当前页/总页数”），按需设置起始编号及跳过的封面页。跳过的页面保持原样；其后第一页从起始编号开始递增。例如，5 页 PDF 跳过 1 页并从 7 开始，后四页显示 `7` 至 `10`，分数格式则显示 `7/5` 至 `10/5`（总页数包含封面）。
4. 修改设置后预览会自动更新，可切换页面逐页检查；页码位于页脚，请确认没有遮挡原有内容。
5. 点击“下载已编号 PDF”取得结果。下载会生成新 PDF，不会覆盖或修改原始 PDF；网页服务默认只监听本机，文件仅在本机处理。

起始编号和跳过页数都必须是大于或等于 0 的整数，跳过页数不能超过 PDF 总页数。空值、非整数、负数或跳过页数超出总页数时，预览或导出会显示错误；修正设置后再检查预览并下载。无法读取或受密码保护的 PDF 也不能添加页码。

## 通过命令行添加页码

为所有页面添加居中页码，从 1 开始：

```bash
pdfquay number-pages input.pdf -o numbered.pdf
```

跳过第一页封面，从 7 开始，在页脚右侧显示“当前页/总页数”：

```bash
pdfquay number-pages input.pdf -o numbered.pdf \
  --position right --format fraction --start 7 --skip 1
```

| 参数 | 可选值或含义 | 默认值 |
| --- | --- | --- |
| `-o`、`--output` | 新 PDF 的保存位置 | 必填 |
| `--position` | `left` 左侧、`center` 居中、`right` 右侧 | `center` |
| `--format` | `number` 纯数字、`fraction` 当前页/总页数 | `number` |
| `--start` | 第一个未跳过页面的编号 | `1` |
| `--skip` | 从文件开头跳过的页数 | `0` |

“总页数”始终是原 PDF 的实际页数，包含封面。例如，4 页 PDF 跳过 1 页、从 7 开始，后三页显示 `7/4`、`8/4`、`9/4`。起始编号只改变显示数字，不改变文件页数。页码叠加在页面页脚区域，下载前请切换页面检查是否与原内容重叠。命令行不会覆盖已有输出文件，也不允许将输出指向原文件。

## 通过命令行整理页面

`--order` 使用原 PDF 页码指定输出顺序。未列出的页面会移除；`--rotate` 按原页码指定顺时针旋转角度，可重复指定，也可用逗号分隔多个参数。

将四页 PDF 整理为第三、第一页、第四页，并将原第四页顺时针旋转 90 度：

```bash
pdfquay organize input.pdf -o organized.pdf --order 3,1,4 --rotate 4:90
```

旋转两页并调整页面顺序：

```bash
pdfquay organize input.pdf -o organized.pdf \
  --order 2,4,1 --rotate 2:180,4:270
```

| 参数 | 含义 |
| --- | --- |
| `input` | 原始 PDF 文件 |
| `-o`、`--output` | 新 PDF 的保存位置，必须是尚不存在的文件 |
| `--order` | 必填，逗号分隔的原页码列表，从 1 开始 |
| `--rotate` | 可选，原页码与旋转角度组成的 `页码:角度`，角度为顺时针 `90`、`180` 或 `270` |

输出文件不会覆盖已有文件，也不能与输入文件相同。页面顺序中每个原页码只能出现一次。

## 使用限制

- 只接受 PDF；网页/API 单次请求上传总量最大为 50 MiB。
- 加密或需要密码的 PDF 暂不支持处理，请先解除密码保护。
- 网页服务默认只监听 `127.0.0.1`。文件在服务进程所在的本机处理，不会发送到云端。
- 预览和导出不会修改原始 PDF；处理结果另存为新文件。

## 故障排查与恢复

- 若系统禁止全局安装 Python 套件（PEP 668），请按“首次使用”创建并启用虚拟环境，再运行 `python -m pip install .`。
- 若冒烟检查提示缺少 Playwright Python 包或找不到兼容 Chromium，先运行 `python -m pip install playwright`，并确认运行环境已有可复用的兼容 Chromium；本项目的冒烟脚本不会下载或安装浏览器。然后从仓库根目录重跑 `python scripts/smoke_pdf_batch_split.py`。
- 上传文件须为可读取、未加密的 PDF，单次请求总量不得超过 50 MiB；“每卷页数”须为大于或等于 `1` 的整数。修复文件或输入后重试，原始 PDF 不会被覆盖。

## 运行检查

在已激活的虚拟环境中安装 Playwright Python 包，并确保运行环境已有兼容的 Chromium，再从仓库根目录运行双面扫描真实浏览器检查：

```bash
python -m pip install playwright
python scripts/smoke_duplex_scan_interleave.py
python scripts/smoke_duplex_scan_merge.py
```

脚本只复用 Playwright 可找到的预装兼容 Chromium，不会下载或安装浏览器；若环境中找不到兼容版本，检查会失败。脚本会启动真实本机服务，通过浏览器上传 PDF、切换背面顺序、检查页序预览并下载结果；双面扫描输入、下载 PDF、关键页面截图和执行记录保存在 `$TMPDIR` 下新建的临时输出目录中。脚本使用本地生成的 PDF 样例，不会连接第三方服务。

```bash
python -m pip install --no-cache-dir .
python -m pip install --no-cache-dir playwright
python -m playwright install --with-deps chromium
python -m compileall -q pdfquay
python -m unittest discover -s tests -v
python tests/e2e_smoke.py
python scripts/smoke_pdf_metadata_edit.py
python scripts/smoke_pdf_add_page_numbers.py
python scripts/smoke_page_extract.py
python scripts/smoke_pdf_page_extract.py
python scripts/smoke_pdfquay_page_extract.py
python scripts/smoke_pdf_page_rotation.py
python scripts/smoke_pdf_rotate_selected_pages.py
python scripts/smoke_pdfquay_page_rotation.py
python scripts/smoke_pdf_split_ranges.py
python scripts/smoke_pdf_batch_split.py
python scripts/smoke_bookmark_chapter_split.py
python scripts/smoke_bookmark_chapter_zip.py
python scripts/smoke_ordered_pdf_merge.py
python scripts/smoke_pdfquay_merge_reorder.py
python scripts/smoke_pdf_clickable_outline.py
python scripts/smoke_duplex_scan_interleave.py
python scripts/smoke_duplex_scan_merge.py
python scripts/smoke_a4_print_copy.py
python -m pdfquay --help
```

2026-12-20 的历史验收使用 Python 3.11.18 运行当时与 `.github/workflows/ci.yml` 完全一致、同序的命令链（不含本次新增的 `python scripts/smoke_duplex_scan_merge.py`），95 项 unittest 和后续所有步骤均通过；完整记录为 `acceptance/evidence/round5/ci-local-head-18855ee.log`（`EXIT_CODE=0`）。另在同一依赖环境、同一 unittest 命令下复现目标 head `142d1a1290bcbf67023e3b3c754ff17304b82b63`：95 项中 2 项失败；修复 head `18855ee9bb35314d1e5dc0970f85dbb8dfccdbac` 为 95 项通过。失败版完整本地日志为 `acceptance/evidence/round5/unittest-target-142d1a1.log`，修复版日志为 `acceptance/evidence/round5/unittest-fixed-18855ee.log`。

真实 Chromium 检查完成网页上传、处理和下载；`pypdf` 核验下载件为 4 页，正文标记顺序为第 1–4 页，页脚编号为 37–40。截图、输入 PDF、下载 PDF、浏览器日志及核验记录保存在 `acceptance/evidence/round5/browser-recovery/`。页码冒烟脚本完整差异见 `acceptance/evidence/round5/smoke-pdf-add-page-numbers-full.diff`；原有页数/标记、浏览器下载、HTTP 响应、错误响应、源文件完整性和服务退出断言均保留，没有弱化。

目标 GitHub Actions [运行 #93（50641614320）](https://github.com/zhyzx35607/pdfquay/actions/runs/50641614320) 的 `head_sha` 是 `142d1a1290bcbf67023e3b3c754ff17304b82b63`；公开页面显示失败，annotation 确认 `python -m unittest discover -s tests -v` 退出码 1。页面提示需登录查看日志；未认证 API 请求受 rate limit（HTTP 403），`gh run view` 也因本机未登录而失败。**官方完整失败日志和官方首个失败用例仍未取得**。`unittest-target-142d1a1.log` 是同一 head 的完整本地复现日志，不是 GitHub 官方日志；其首个失败用例与修复说明见 `acceptance/evidence/round5/target-run-investigation.md`。

2026-12-20 已按要求强推到 `ai/auto-20261220-pdfquay-unittest-entry-recovery`，并用 `git ls-remote` 核对远端 ref 与本地 HEAD 一致。workflow 仅监听推送到 `main` 和目标为 `main` 的 pull request；直接推送此工作分支不会单独触发 CI。推送后的匿名 Actions API 查询返回 HTTP 403（rate limit），本机 `gh` 未认证，因此任何关联 PR 的运行或新远端 CI 结果仍未核验。

端到端冒烟检查会生成包含 5 页正文标记、已有书签和旋转页的 PDF，实际启动本机网页服务并通过浏览器操作、下载。检查使用 `pypdf` 核对目录标题与目标页、已有书签、页数、正文顺序和旋转值，并确认源文件哈希不变；同时回归拆分、合并和指定页旋转入口。截图、下载文件和运行日志保存在 `$TMPDIR` 下新建的 `pdfquay-clickable-outline-*` 目录中。

`scripts/smoke_page_extract.py` 是页面抽取的 HTTP 冒烟检查：生成带有不同正文标记的 12 页 PDF，启动使用临时端口的本机服务，验证 PNG 预览及 `2-4,7,10-12` 抽取结果。检查会使用 `pypdf` 核对新 PDF 的 7 页内容和顺序，确认越界请求返回中文错误，并校验原始文件未被修改；运行结束后关闭临时服务并清理临时文件。

`scripts/smoke_pdf_page_extract.py` 使用 Playwright 操作真实浏览器，上传测试 PDF、填写页码顺序、检查网页中的导出顺序列表并下载结果。脚本复用运行环境中预装的兼容 Chromium，不会下载或安装浏览器；检查会核对下载 PDF 的页数、正文内容、页面顺序和原有旋转角度，并确认源文件未被修改。运行结束后会关闭临时服务并清理临时文件。

`scripts/smoke_pdf_page_rotation.py` 通过本机 HTTP 服务验证按页码范围旋转页面的下载结果、页面顺序、旋转角度及原始文件完整性，并确认临时文件已清理。

`scripts/smoke_pdf_rotate_selected_pages.py` 使用真实浏览器检查组合页码范围的 90° 旋转和下载，保留截图、下载文件、退出码和逐页结果。

`scripts/smoke_pdfquay_page_rotation.py` 同时通过真实 HTTP 请求和 Playwright 浏览器流程启动本机服务、上传五页合成 PDF、下载处理结果，并核对第 2、4 页旋转 90° 后的角度、未选页面内容、页序、PDF 可读取性及源文件哈希。

`scripts/smoke_pdf_split_pages.py` 是页面拆分的 HTTP 冒烟检查：通过真实本机 HTTP 请求验证 ZIP 中每个 PDF 的页数、页面内容及顺序，检查无效格式和越界页码均返回 HTTP 400 与明确中文提示，并确认原始文件未被修改。

`scripts/smoke_bookmark_chapter_split.py` 验证按一级书签起点拆分章节的页码范围、ZIP 下载结果和输入错误响应，并确认原始 PDF 未被修改。

`scripts/smoke_bookmark_chapter_zip.py` 是章节 ZIP 拆分的新增冒烟检查；也可按本节“按章节书签拆分 PDF”的说明单独运行。

章节拆分样例可用 `examples/bookmark_chapters/generate_sample.py` 生成；本地流程冒烟检查命令为 `python scripts/smoke_pdfquay_bookmark_chapters.py --launch`。

`scripts/smoke_ordered_pdf_merge.py` 是有序合并的 HTTP 冒烟检查：通过重复的 `files` 表单字段按指定顺序上传多个 PDF，检查下载响应、合并后页面标记的顺序、无效文件的中文错误响应，以及原始文件是否保持不变。

`scripts/smoke_pdfquay_merge_reorder.py` 是合并页面重排的真实浏览器冒烟检查，需要 Playwright 和预装的兼容 Chromium。脚本使用两份 2 页、3 页的合成 PDF，核对多选顺序与各文件页数，调整文件顺序和页面顺序，预览后下载并通过 `pypdf` 重新读取 PDF，确认建议文件名 `已合并_合并文档.pdf` 与页序 B1、A1、B2、A2、B3；同时确认源文件哈希不变、服务临时文件已清理且没有浏览器脚本错误或 HTTP 5xx 响应。运行方式见“按顺序合并多个 PDF”的“本地复验”。

首次冷启动服务时，在仓库根目录安装项目依赖并启动网页：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
python3 -m venv "$TMPDIR/pdfquay-venv"
source "$TMPDIR/pdfquay-venv/bin/activate"
python -m pip install --upgrade pip
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

如需运行章节书签浏览器冒烟检查，另安装 Playwright Python 包，并确保本机已有兼容的 Chromium；在仓库根目录执行：

```bash
python -m pip install playwright
python scripts/smoke_pdf_clickable_outline.py
```

冒烟检查会复用运行环境中的 Chromium，不会自动下载浏览器。它验证章节书签网页流程、下载 PDF 中的书签及错误提示。

查看命令行帮助：

```bash
pdfquay --help
pdfquay number-pages --help
pdfquay organize --help
```

## 许可

采用 [MIT 许可证](LICENSE)。
