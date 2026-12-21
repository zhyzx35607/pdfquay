# 双面扫描交错合并样例

生成器会创建正面扫描 PDF，以及背面页序为正序或倒序的两种 PDF。所有页均带有可提取的唯一标记，不含真实数据；生成的文件保存在仓库外，不会提交 PDF 样例。

## 生成样例

在仓库根目录、已安装 PDFQuay 依赖的 Python 环境中，将输出目录设在仓库外并运行：

```bash
export TMPDIR="${TMPDIR:-$HOME/.cache/pdfquay-tmp}"
python examples/duplex_scan/generate_samples.py "$TMPDIR/duplex_scan_samples"
```

| 文件 | 来源页标记 | 适用选项 |
| --- | --- | --- |
| `front_scan.pdf` | 正面 1、3、5 | 正面扫描件 |
| `back_scan_reverse.pdf` | 背面 6、4、2 | 勾选“背面页序倒序（从最后一页开始）” |
| `back_scan_normal.pdf` | 背面 2、4、6 | 不勾选倒序 |

## 上传与下载

按仓库根目录 `README.md` 的“安装与启动”安装依赖并运行 `pdfquay serve --host 127.0.0.1 --port 8000`。打开 <http://127.0.0.1:8000>，选择“双面扫描重组”，将 `front_scan.pdf` 上传到“正面 PDF 文件”，将 `back_scan_reverse.pdf` 上传到“背面 PDF 文件”。勾选背面倒序后，页序预览应为正面 1、背面 2、正面 3、背面 4、正面 5、背面 6；点击“下载重组后的 PDF”后，可从下载件提取相同顺序的标记。

若改用 `back_scan_normal.pdf`，请取消倒序选项，预览仍应是正面 1、背面 2、正面 3、背面 4、正面 5、背面 6。此页序预览会逐项列出输出位置、来源文件和来源页码。
