# 多 PDF 页面重排示例

本示例生成两份不含真实数据、页数不同的 PDF，并在下载后用 `pypdf` 重新读取，核对输入页数、每页标记和合并输出顺序。它演示的是在网页中调整多个文件的页面顺序，不会修改原始文件。

## 生成输入文件

在仓库根目录运行以下命令。生成目录必须位于仓库之外，且不能已有同名 PDF：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
mkdir -p "$TMPDIR"
python examples/merge_reorder/generate_sample.py "$TMPDIR/pdfquay-merge-reorder-samples"
```

生成文件如下：

| 文件 | 页数 | 页面标记 |
| --- | ---: | --- |
| `merge_A.pdf` | 2 | `PDFQUAY-MERGE-REORDER-A-1`、`PDFQUAY-MERGE-REORDER-A-2` |
| `merge_B.pdf` | 3 | `PDFQUAY-MERGE-REORDER-B-1`、`PDFQUAY-MERGE-REORDER-B-2`、`PDFQUAY-MERGE-REORDER-B-3` |

## 网页中重排并合并

启动 PDFQuay 并打开本机网页，在“合并 PDF”中按 A、B 的顺序选择两个样例。将“合并方式”切换为“逐页调整顺序”，再将输出页面列表调整为：

```text
B-1、A-1、B-2、A-2、B-3
```

可拖动页面卡片，或使用卡片上的上移、下移按钮。确认列表后点击“下载合并后的 PDF”，将结果保存到样例目录，例如 `$TMPDIR/pdfquay-merge-reorder-samples/merged.pdf`。

## 验证下载结果

在仓库根目录运行校验器。它会用 `pypdf` 打开两份输入和下载文件，确认输入页数分别为 2、3 页，页面正文标记正确，且输出恰好为 5 页并按指定顺序排列：

```bash
python examples/merge_reorder/verify_output.py \
  "$TMPDIR/pdfquay-merge-reorder-samples" \
  "$TMPDIR/pdfquay-merge-reorder-samples/merged.pdf"
```

成功时输出：

```text
验证通过：merge_A.pdf 为 2 页、merge_B.pdf 为 3 页；合并结果为 5 页，标记顺序 B-1、A-1、B-2、A-2、B-3。
```
