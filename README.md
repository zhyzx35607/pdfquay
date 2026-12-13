# pdfquay

pdfquay 是一款在本机运行的 PDF 整理工具。你可以提取指定页面、添加页码，或为长文档创建可点击的章节书签。文件由本机处理，无需注册或上传到云端；导出时会生成新文件，保留原始文件。

## 功能亮点

- **提取页面：**按指定顺序将单页和连续页提取到一个新 PDF，允许重复选取同一页。
- **章节书签：**读取并编辑 PDF 中已有的书签，新增、改名、删除、上下移动章节，并组织成两级目录。
- **章节导航：**为每个书签指定目标页；点击书签可定位到对应页面预览，导出的 PDF 可在常见阅读器中通过书签跳转。
- **页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”；可设置起始编号并跳过封面。
- **页面预览：**切换页面查看实际效果，再下载处理后的 PDF。
- **本机处理：**网页服务默认只监听本机地址，文件不会发送到云端。网页上传限制为 50 MiB，命令行不受此限制。

## 安装命令行工具和网页工具

需要 Python 3.10 或更新版本。安装命令会一并安装 Flask、PyMuPDF 和 pypdf。

```bash
git clone https://github.com/zhyzx35607/pdfquay.git
cd pdfquay
export TMPDIR="${TMPDIR:-/tmp}/pdfquay"
mkdir -p "$TMPDIR"
python3 -m venv "$TMPDIR/venv"
. "$TMPDIR/venv/bin/activate"
python -m pip install .
```

在同一终端运行 `pdfquay --help` 查看可用命令。使用命令行提取页面不需要启动网页服务。

## 通过命令行提取页面

**一键示例：**下面的命令先生成一个包含 4 个空白页的 PDF，再提取第 1、3、4 页。各页宽度依次为 72、144、216、288 点，便于核对顺序。示例不会覆盖已有文件；如果 `/tmp/input.pdf` 或 `/tmp/excerpt.pdf` 已存在，请先换用其他路径。

```bash
python -c "from pypdf import PdfWriter; writer=PdfWriter(); [writer.add_blank_page(width=72*page,height=72) for page in range(1,5)]; source=open('/tmp/input.pdf','xb'); writer.write(source); source.close()" && pdfquay extract /tmp/input.pdf --pages 1,3-4 --output /tmp/excerpt.pdf
```

打开 `/tmp/excerpt.pdf` 可看到 3 页，页面宽度依次为 72、216、288 点；原文件 `/tmp/input.pdf` 仍有 4 页。处理自己的文件时，只需运行提取命令：

```bash
pdfquay extract input.pdf --pages 4,1-2,1 --output excerpt.pdf
```

`--pages` 按原 PDF 的实际页序计数，封面算第 1 页。用英文逗号分隔页码，用连字符表示包含首尾的连续范围。选页顺序和重复页都会保留，因此 `4,1-2,1` 会依次导出第 4、1、2、1 页。

如果提取失败，命令会在标准错误中给出提示并以非零状态退出。可按以下方式排查：

- **页码错误：**至少选择一页，不能留空项（如 `1,,2`）或使用反向区间（如 `4-3`）。要倒序提取这两页，请写 `4,3`。对 4 页文件，`0` 和 `5` 都越界。
- **无法读取文件：**检查输入路径，确认 PDF 完整、未加密且至少有一页。
- **输出路径冲突：**`--output` 必须指向新文件，不能与输入文件相同，也不能覆盖已有文件。重试时请换一个文件名。

## 通过网页提取页面

```bash
pdfquay serve --host 127.0.0.1 --port 8000
```

也可以运行 `pdfquay serve` 或 `python -m pdfquay serve` 使用默认地址和端口。

1. 打开 <http://127.0.0.1:8000>，选择“提取页面”，上传上例的 `/tmp/input.pdf` 或自己的 PDF。
2. 在“页码范围”中输入 `1,3-4`。选页规则与命令行相同。列表会按顺序列出原 PDF 的第 1、3、4 页，并显示“已选择 3 页”。
3. 点击列表中的页面预览原文。用 ↑、↓ 调整顺序，用 × 移除不需要的项。例如，点击第 4 页旁的 ↑，将它移到第 3 页之前。
4. 点击“下载提取后的 PDF”。按上例调整后，新文件依次包含原 PDF 的第 1、4、3 页，原文件保持不变。

如果页码无效，输入框下方会提示原因，下载按钮暂不可用。请根据原文件总页数修正页码，至少保留一页。如果上传失败，请确认文件完整、未加密，且未超过网页上传限制。

## 给长 PDF 添加章节书签

1. 在浏览器中打开 pdfquay，选择“章节书签”工具并上传 PDF。已有书签会显示在章节列表中。
2. 例如，为一本六页以上的手册添加章节：新建一级书签“第一章 使用入门”，将目标页设为第 2 页；再新建二级书签“安装”，将目标页设为第 3 页。
3. 继续添加章节，并用上下移动、改名、删除和级别调整操作整理目录。点击列表中的章节可跳到相应页面预览；修改目标页后可再次检查位置。
4. 点击“下载带书签 PDF”。下载文件包含整理后的两级目录，原始 PDF 不会被覆盖。用阅读器打开成品，展开书签栏并点击章节即可跳转。

新建书签后可随时调整层级和顺序。二级书签隶属于其前面的一级书签；将书签调整为一级后，它会成为独立章节。目标页按 PDF 页码填写，从第 1 页开始。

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
```

查看命令行帮助：

```bash
pdfquay --help
pdfquay extract --help
pdfquay number-pages --help
```

## 许可

采用 [MIT 许可证](LICENSE)。
