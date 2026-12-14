# pdfquay

pdfquay 是一个在本机运行的 PDF 页面工具。它可以按页码范围提取页面、添加页码，或编辑可点击的章节书签。PDF 在本机处理，默认只监听 `127.0.0.1`，不会上传到云端。网页上传的单个文件最大为 50 MiB。导出操作都会生成新文件，原始 PDF 不会被覆盖。

## 功能

- **提取页面**：输入单页或连续页码范围，按指定顺序生成新的 PDF。
- **添加页码**：在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”，可设置起始编号并跳过封面。
- **章节书签**：读取和编辑已有书签，新增、改名、删除、调整顺序和层级，并将书签定位到指定页面。
- **实时预览**：在下载前查看页面效果和书签目标页。
- **命令行与网页**：常用操作可通过 `pdfquay` 命令完成，页面整理也可在浏览器中完成。

## 安装与启动

需要 Python 3.10 或更新版本。安装会同时安装 Flask、PyMuPDF 和 pypdf。

### 分步安装

```bash
git clone https://github.com/zhyzx35607/pdfquay.git
cd pdfquay
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。保持启动命令运行即可使用网页工具，按 `Ctrl-C` 停止服务。安装后也可以使用 `python -m pdfquay serve` 启动。

### 一键安装并启动

在可以使用 POSIX shell 的环境中，从空目录执行以下命令即可完成克隆、安装和启动：

```bash
git clone https://github.com/zhyzx35607/pdfquay.git && cd pdfquay && python3 -m venv .venv && . .venv/bin/activate && python -m pip install . && python -m pdfquay serve --host 127.0.0.1 --port 8000
```

如果已经在项目目录并完成安装，直接运行下面这一条即可启动：

```bash
python -m pdfquay serve
```

Windows PowerShell 激活虚拟环境的命令为 `.venv\\Scripts\\Activate.ps1`，激活后使用相同的 `python -m pip install .` 和 `python -m pdfquay serve` 命令。

## 网页端提取页面

网页端的页码从 **1** 开始，范围的两端都包含在结果中。多个页码或范围用英文逗号分隔，输入顺序会保留。例如：

| 输入 | 结果 |
| --- | --- |
| `1` | 第 1 页 |
| `2-4` | 第 2、3、4 页 |
| `1-3,5` | 第 1、2、3、5 页，共 4 页 |
| `3,1-2` | 按第 3、1、2 页的顺序写入 |

页码之间可以有空格，如 `1-3, 5`。范围不能倒序，页码也不能超过 PDF 的总页数。输入重复页码时，重复页会按输入顺序再次写入。

### 从启动到下载的实测步骤

下面的步骤使用仓库中的 `acceptance/sample.pdf`，该文件有 6 页。

1. 在项目目录运行 `pdfquay serve --host 127.0.0.1 --port 8000`，打开 <http://127.0.0.1:8000>。
2. 在工具栏切换到“**提取页面**”。
3. 点击上传区域，选择 `acceptance/sample.pdf`，等待页面信息读取完成。界面会显示“总页数 6”。
4. 在“页码范围”输入框中输入 `1-3, 5`。界面会校验格式，并显示原 PDF 总页数和将提取的 4 页。
5. 点击“**下载提取后的 PDF**”。浏览器会下载新 PDF，选择保存位置并将其命名为 `extracted.pdf`。
6. 打开下载文件检查页面顺序。也可以在项目目录执行下面的命令确认文件包含 4 页：

   ```bash
   python -c "from pypdf import PdfReader; print(len(PdfReader('extracted.pdf').pages))"
   ```

上传文件、解析页码和生成下载文件都在本机完成。提取过程不会修改 `acceptance/sample.pdf`。

## 命令行提取页面

`extract-pages` 接受一个输入 PDF、一个页码范围字符串和一个输出路径：

```bash
pdfquay extract-pages input.pdf --pages "1-3,5" -o extracted.pdf
```

也可以使用模块入口：

```bash
python -m pdfquay extract-pages input.pdf --pages "3,1-2" -o reordered.pdf
```

命令执行成功后会打印输出文件位置。页码按输入顺序保留，输入文件和输出文件不能是同一路径。输出文件已存在时，命令会报错并保留原文件。

### 使用 HTTP API 提取

网页服务提供 `POST /api/extract-pages`，使用 `file` 上传 PDF，使用 `pages` 传入范围字符串。下面的请求会将响应保存为 `extracted.pdf`：

```bash
curl -X POST \
  -F 'file=@input.pdf' \
  -F 'pages=1-3,5' \
  http://127.0.0.1:8000/api/extract-pages \
  -o extracted.pdf
```

请求成功时响应体是 PDF 文件。输入无效时返回包含 `error` 字段的 JSON 错误信息。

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

“总页数”始终是原 PDF 的实际页数，包含封面。例如，4 页 PDF 跳过 1 页、从 7 开始，后三页显示 `7/4`、`8/4`、`9/4`。起始编号只改变显示数字，不改变文件页数。页码叠加在页面页脚区域，下载前请在网页预览中检查是否与原内容重叠。命令行不会覆盖已有输出文件，也不允许将输出指向原文件。

## 网页端章节书签

1. 在浏览器中打开 pdfquay，选择“**章节书签**”并上传 PDF。已有书签会显示在章节列表中。
2. 在预览中定位页面，点击“新增一级书签”，编辑标题和目标页。再用“新增二级书签”建立子章节。
3. 使用上移、下移、提升为一级、设为二级、改名和删除操作整理目录。点击章节行可跳转到其目标页预览。
4. 点击“**下载带章节书签的 PDF**”。导出的文件包含整理后的两级目录，原始 PDF 不会被覆盖。

书签目标页按 PDF 页码填写，从第 1 页开始。二级书签隶属于它前面的一级书签。提升为一级后会成为独立章节。

## 常用检查

运行单元测试：

```bash
python -m unittest discover -s tests -v
```

运行端到端冒烟检查：

```bash
python tests/e2e_smoke.py
```

查看帮助：

```bash
pdfquay --help
pdfquay extract-pages --help
pdfquay number-pages --help
```

## 故障排查

- **找不到 `pdfquay` 命令**：确认已激活 `.venv`，或改用 `python -m pdfquay ...`。
- **端口已被占用**：使用其他端口启动，例如 `pdfquay serve --port 8001`，然后打开 <http://127.0.0.1:8001>。
- **无法读取 PDF**：确认文件完整且未加密。当前版本不处理密码保护的 PDF。
- **上传失败**：单个文件不能超过 50 MiB，并且必须是 PDF 文件。
- **页码范围无效**：使用 `1`、`2-4` 或 `1-3,5` 这样的格式，页码不能超过界面显示的总页数。

## 许可

本项目采用 [MIT 许可证](LICENSE)。
