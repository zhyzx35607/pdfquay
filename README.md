# pdfquay

pdfquay 是一款在本机运行的 PDF 整理工具。你可以为 PDF 添加页码，也可以为长文档创建可点击的章节书签。文件由本机处理，无需注册或上传到云端；导出时会生成新文件，保留原始文件。

## 功能亮点

- **章节书签：**读取并编辑 PDF 中已有的书签，新增、改名、删除、上下移动章节，并组织成两级目录。
- **章节导航：**为每个书签指定目标页；点击书签可定位到对应页面预览，导出的 PDF 可在常见阅读器中通过书签跳转。
- **页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”；可设置起始编号并跳过封面。
- **双面扫描整理：**将分别扫描的正面页与背面页按阅读顺序交错合并；支持先反转倒序扫描的背面页。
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

## 整理双面扫描 PDF

将纸张正面和背面分别扫描为两个 PDF，再按每张纸的阅读顺序交错合并。常见情形是翻动纸叠后扫描背面，背面页在扫描文件中与正面页顺序相反：

```text
原稿阅读顺序：  第 1 张       第 2 张       第 3 张
                [正面 1｜背面 1] [正面 2｜背面 2] [正面 3｜背面 3]

正面扫描文件：  正面 1 → 正面 2 → 正面 3
背面扫描文件：  背面 3 → 背面 2 → 背面 1   （翻面后常见的倒序）
反转背面后：    背面 1 → 背面 2 → 背面 3
整理后的 PDF：  正面 1 → 背面 1 → 正面 2 → 背面 2 → 正面 3 → 背面 3
```

命令行示例：

```bash
pdfquay duplex fronts.pdf backs.pdf --reverse-back -o restored.pdf
```

`fronts.pdf` 和 `backs.pdf` 分别是正面页、背面页的扫描文件。`--reverse-back` 会先将 `backs.pdf` 的页面顺序反转，再按“正面 1、背面 1、正面 2、背面 2……”交错合并。如果背面扫描文件本来就是阅读顺序，请省略该选项。正面页可以比背面页多一页（例如末张纸背面为空或未扫描），此时最后一张正面页会保留在输出末尾；除此之外两份文件的页数应相同。输出是新文件，不会覆盖输入文件或已有文件。

也可以在网页中操作：运行 `pdfquay serve` 并打开 <http://127.0.0.1:8000>，选择“双面扫描整理”，分别载入正面页和背面页 PDF；背面页是倒序时启用反转选项，然后点击下载整理后的 PDF。网页处理也在本机完成，原始文件不会被覆盖。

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
pdfquay number-pages --help
pdfquay duplex --help
```

运行双面扫描网页冒烟检查前，安装 Playwright Python 包与 Chromium 浏览器：

```bash
python -m pip install playwright
python -m playwright install chromium
```

然后在已激活的项目虚拟环境中执行：

```bash
python scripts/smoke_duplex_scan.py
```

## 许可

采用 [MIT 许可证](LICENSE)。
