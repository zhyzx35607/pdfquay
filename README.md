# pdfquay

在本地为 PDF 批量添加页码，先预览位置，再下载新文件。适合整理讲义、合同附件和扫描资料，无需注册或上传云端。

## 功能

- 页脚左侧、居中、右侧三种位置，支持纯数字和“当前页/总页数”两种格式。
- 自定义起始编号和跳过封面页数，跳过的页面不添加页码。
- 网页可切换页面查看实际叠加预览，也可通过命令行处理文件。
- 保留原 PDF 的页面尺寸、方向与正文，另存编号文件，原文件保持不变。

## 安装与运行

需要 Python 3.10 或更新版本。依赖 PyMuPDF、Flask 和 pypdf，由安装命令自动安装。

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

打开 <http://127.0.0.1:8000>，选择 PDF，设置位置、格式、起始编号和跳过页数，检查预览后下载。服务默认在本机运行；文件由本地服务处理。

已安装后，一条命令启动网页：

```bash
pdfquay serve
```

也可以使用 `python -m pdfquay` 代替 `pdfquay`。

## 命令行示例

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

“总页数”始终是原 PDF 的实际页数，包含封面。例如，4 页 PDF 跳过 1 页、从 7 开始，后三页显示 `7/4`、`8/4`、`9/4`。起始编号只改变显示数字，不改变文件页数。

页码叠加在现有页面的页脚区域，可能与原有页脚重叠；请在下载前切换页面检查预览。命令行不允许将输出指向原文件。

查看完整帮助：

```bash
pdfquay --help
pdfquay number-pages --help
```

## 验证

安装项目后运行功能测试和本地端到端冒烟测试：

```bash
python -m unittest discover -s tests -v
python tests/e2e_smoke.py
```

端到端冒烟测试会通过命令行和本地网页服务为 PDF 添加页码，并检查预览、下载、原文件、页面尺寸、方向与正文。

## 许可

采用 [MIT 许可证](LICENSE)。
