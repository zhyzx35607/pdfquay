# pdfquay

pdfquay 是一款在本机运行的 PDF 整理工具。你可以为 PDF 添加页码，也可以为长文档创建可点击的章节书签。文件由本机处理，无需注册或上传到云端；导出时会生成新文件，保留原始文件。

## 功能亮点

- **章节书签：**读取并编辑 PDF 中已有的书签，新增、改名、删除、上下移动章节，并组织成两级目录。
- **章节导航：**为每个书签指定目标页；点击书签可定位到对应页面预览，导出的 PDF 可在常见阅读器中通过书签跳转。
- **页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”；可设置起始编号并跳过封面。
- **旋转页面：**按页码选择 PDF 中的页面，顺时针旋转 90°、180° 或 270°，并逐页预览结果。
- **页面预览：**切换页面查看实际效果，再下载处理后的 PDF。
- **本机处理：**网页服务默认只监听本机地址；上传文件不会发送到云端。单个文件最大为 50 MiB。

## 安装与启动

需要 Python 3.10 或更新版本。安装命令会一并安装 Flask、PyMuPDF 和 pypdf。

```bash
git clone https://github.com/zhyzx35607/pdfquay.git
cd pdfquay
export TMPDIR="${TMPDIR:-/tmp}/pdfquay"
mkdir -p "$TMPDIR"
python3 -m venv "$TMPDIR/venv"
. "$TMPDIR/venv/bin/activate"
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000> 即可使用。安装完成后，可以直接运行 `pdfquay serve` 启动网页工具；也可以运行 `python -m pdfquay serve`。

## 给长 PDF 添加章节书签

1. 在浏览器中打开 pdfquay，选择“章节书签”工具并上传 PDF。已有书签会显示在章节列表中。
2. 例如，为一本六页以上的手册添加章节：新建一级书签“第一章 使用入门”，将目标页设为第 2 页；再新建二级书签“安装”，将目标页设为第 3 页。
3. 继续添加章节，并用上下移动、改名、删除和级别调整操作整理目录。点击列表中的章节可跳到相应页面预览；修改目标页后可再次检查位置。
4. 点击“下载带书签 PDF”。下载文件包含整理后的两级目录，原始 PDF 不会被覆盖。用阅读器打开成品，展开书签栏并点击章节即可跳转。

新建书签后可随时调整层级和顺序。二级书签隶属于其前面的一级书签；将书签调整为一级后，它会成为独立章节。目标页按 PDF 页码填写，从第 1 页开始。

## 在网页中旋转指定页面

1. 上传一份包含横向和纵向页面的 PDF，然后切换到“旋转页面”工具。
2. 在页码框中输入 `2, 4-5`，选择顺时针 `90°`。
3. 使用上一页、下一页逐页检查预览，确认选中的页面方向符合需要。
4. 点击“下载已旋转 PDF”保存结果。选中页面会在其原有旋转基础上增加所选角度，未选中的页面保持原样，原始文件不会被覆盖。

页码从 1 开始，使用逗号分隔单页和范围，例如 `1, 3-5`。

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

## 运行检查

```bash
python -m unittest discover -s tests -v
python tests/e2e_smoke.py
```

成功时，网页和命令行冒烟检查会输出 `PDFQuay number-pages CLI and local web smoke test passed`。

运行选页旋转的浏览器冒烟检查前，安装 Playwright 和 Chromium：

```bash
python -m pip install playwright
python -m playwright install chromium
python scripts/smoke_selected_page_rotation.py --launch
```

查看命令行帮助：

```bash
pdfquay --help
pdfquay number-pages --help
```

## 已知限制

- 需要 Python 3.10 或更新版本。
- 单个上传文件最大为 50 MiB。
- 加密或受密码保护的 PDF 不受支持。
- 页面旋转仅支持顺时针 90°、180° 或 270°。
- 旋转页码必须位于 PDF 的实际页数范围内。
- 导出会生成新 PDF，不会覆盖原始文件。
- 章节书签编辑仅支持两级目录。
- 命令行目前提供添加页码功能；页面旋转请在网页工具中操作。

## 许可

采用 [MIT 许可证](LICENSE)。
