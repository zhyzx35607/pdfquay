# pdfquay

pdfquay 是一款在本机运行的 PDF 整理工具。你可以为 PDF 添加页码，也可以为长文档创建可点击的章节书签。文件由本机处理，无需注册或上传到云端；导出时会生成新文件，保留原始文件。

## 功能亮点

- **章节书签（网页端）：**读取并编辑 PDF 中已有的页面书签，可新增、改名、删除、上下移动和整理为两级目录；目前没有书签命令行子命令。超过两级的现有书签在编辑时会折叠到二级，不能定位到页面的外部链接不会列入目录。
- **章节导航：**为每个书签指定目标页；书签页码按 PDF 文件中的页面顺序从 1 开始，不是页面上印刷的页码，也不读取 PDF 自定义页标签。点击书签可定位到对应页面预览，导出的 PDF 可在常见阅读器中通过书签跳转。
- **页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”；可设置起始编号并跳过封面。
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

## 给 PDF 添加章节书签

1. 运行 `pdfquay serve`，在浏览器打开 <http://127.0.0.1:8000>，上传 PDF 并选择“章节书签”；已有书签会载入列表。
2. 新建一级或二级书签，填写标题和目标页；也可改名、删除、调整层级或顺序。点击书签标题可跳到对应页面预览。
3. 点击“下载带书签 PDF”，再用 PDF 阅读器打开检查书签导航。导出为新文件，上传的原始文件不会被覆盖或修改。

目标页按 PDF 的文件页序填写：PDF 中第一个页面始终是第 1 页，即使页面印着其他页码或文档使用罗马数字等页码也一样。上移、下移只调整同一父级下的同级书签；二级书签属于其前面的一级书签，提升为一级后会紧接在原父级之后。书签编辑目前仅通过网页提供；命令行支持的是添加页码功能。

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
```

## 许可

采用 [MIT 许可证](LICENSE)。
