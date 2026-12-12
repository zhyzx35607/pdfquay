# pdfquay

pdfquay 是一款在本机运行的 PDF 整理工具，提供网页界面和命令行。它可以合并多个 PDF、添加页码、编辑章节书签。文件在本机处理，无需注册或上传到云端；处理结果另存为新文件，原始文件保持不变。

## 功能

- **合并 PDF：**将多个 PDF 按指定顺序合并为一个文件。网页端支持拖放或使用上下箭头调整顺序；命令行支持输入多个文件，也支持输入目录。
- **添加页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”；可设置起始编号并跳过封面。
- **编辑章节书签：**读取并编辑 PDF 中已有的书签，新增、改名、删除、调整顺序，并组织成两级目录。
- **预览与检查：**在导出页码或书签前预览 PDF 页面，确认效果和书签目标页。
- **本机处理：**网页服务默认只监听本机地址。网页上传总量上限为 50 MiB；命令行不受此网页上传限制。

## 安装

需要 Python 3.10 或更新版本。安装时会一并安装 Flask、PyMuPDF 和 pypdf。

```bash
git clone https://github.com/zhyzx35607/pdfquay.git
cd pdfquay
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

Windows PowerShell 激活虚拟环境的命令为：

```powershell
.venv\Scripts\Activate.ps1
```

## 网页版

安装后启动本机网页服务：

```bash
pdfquay serve
```

默认监听 `127.0.0.1:8000`。在浏览器打开 <http://127.0.0.1:8000>，选择“合并 PDF”“添加页码”或“章节书签”即可使用。也可以显式指定监听地址和端口：

```bash
pdfquay serve --host 127.0.0.1 --port 8000
```

网页合并至少需要两个 PDF，文件会按列表从上到下的顺序合并。PDF 文件若有密码保护，请先解除保护再处理。

## 命令行

### 合并 PDF

按给定顺序合并多个文件：

```bash
pdfquay merge a.pdf b.pdf -o merged.pdf
```

也可以将目录作为输入，目录中的 PDF 按文件名升序合并：

```bash
pdfquay merge ./pdfs -o merged.pdf
```

建议给文件名前加序号（如 `01-cover.pdf`、`02-chapter.pdf`），以明确合并顺序。合并至少需要两个 PDF；加密或损坏的文件无法处理。`-o` 指定输出文件，已有文件不会被覆盖。

### 添加页码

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
| `--start` | 跳过页面之后的起始编号 | `1` |
| `--skip` | 从文件开头跳过的页数 | `0` |

“总页数”始终是原 PDF 的实际页数，包含封面。例如，4 页 PDF 跳过 1 页、从 7 开始，后三页显示 `7/4`、`8/4`、`9/4`。起始编号只改变显示数字，不改变文件页数。页码叠加在页脚区域，建议先在网页中预览，确认不会与原内容重叠。命令行不会覆盖已有输出文件，也不允许将输出指向原文件。

## 章节书签

在网页中选择“章节书签”并打开 PDF 后，可以读取和编辑已有书签，也可以添加两级章节目录。为书签设置目标页后，点击书签即可在预览中定位到对应页面。导出的 PDF 可在常见阅读器中通过书签跳转。

二级书签隶属于其前面的一级书签；将书签调整为一级后，它会成为独立章节。目标页按 PDF 页码填写，从第 1 页开始。

## 开发与检查

运行测试：

```bash
python -m unittest discover -s tests -v
```

查看命令行帮助：

```bash
pdfquay --help
pdfquay merge --help
pdfquay number-pages --help
```

也可以不安装命令行入口，使用 `python -m pdfquay serve` 启动网页工具。

## 许可

采用 [MIT 许可证](LICENSE)。
