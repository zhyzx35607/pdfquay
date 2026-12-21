# 按文件顺序合并样例

本目录提供一个生成器，可创建三份各含两页的演示 PDF，用来验证浏览器按**整份文件**排序合并的流程。页面内容只包含 `PDFQUAY-MERGE-A-1` 等合成标记和“脱敏演示样例 · 不含真实数据”提示；这些文件从未包含真实个人、客户或业务信息。它们是安全的合成样例，不是对真实 PDF 进行脱敏或遮盖的工具。

## 生成样例

先在仓库外设置临时目录，并在仓库根目录、已安装项目依赖的 Python 环境中运行生成器。输出目录是必填参数；脚本只会在指定目录中生成 PDF，并拒绝将样例写入仓库目录：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
python examples/pdf_merge/generate_samples.py "$TMPDIR/pdf_merge_samples"
```

脚本使用项目依赖 PyMuPDF 和内置字体，无需其他依赖。生成器会创建以下文件，不会向仓库添加 PDF：

| 文件 | 页数 | 页面标记 |
| --- | ---: | --- |
| `merge_A.pdf` | 2 | `PDFQUAY-MERGE-A-1`、`PDFQUAY-MERGE-A-2` |
| `merge_B.pdf` | 2 | `PDFQUAY-MERGE-B-1`、`PDFQUAY-MERGE-B-2` |
| `merge_C.pdf` | 2 | `PDFQUAY-MERGE-C-1`、`PDFQUAY-MERGE-C-2` |

## 在浏览器中验证

如果尚未安装或启动 PDFQuay，请先按仓库根目录 README 的“安装与启动”设置 Python 3.10+ 虚拟环境、安装项目并运行本机服务：

```bash
pdfquay serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>，选择“合并 PDF”，依次加入 `merge_A.pdf`、`merge_B.pdf`、`merge_C.pdf`。三份样例总大小远低于单次合并的 **50 MiB** 合计上限。使用文件列表中的 ↑、↓ 按钮把 `merge_C.pdf` 移到最前，再下载合并结果。预期输出页标记顺序为 C-1、C-2、A-1、A-2、B-1、B-2；每份文件内部页序保持不变。

此示例只验证文件级顺序，不会交错单页。若要将 A、B 文件的页交错为 A-1、B-1、A-2、B-2，请参阅根目录 README 的“页面级重排：交错单页的独立选项”。
