# 指定页面旋转样例

本目录提供一个可重复生成的五页 PDF。页面文字均为合成标签，每页都有可搜索的唯一标记。

| 原页码 | 页面标记 | 生成时已有旋转 |
| --- | --- | --- |
| 1 | `PDFQUAY-SELECTED-ROTATION-PAGE-1` | 0° |
| 2 | `PDFQUAY-SELECTED-ROTATION-PAGE-2` | 90° |
| 3 | `PDFQUAY-SELECTED-ROTATION-PAGE-3` | 0° |
| 4 | `PDFQUAY-SELECTED-ROTATION-PAGE-4` | 90° |
| 5 | `PDFQUAY-SELECTED-ROTATION-PAGE-5` | 0° |

## 生成样例 PDF

将 `TMPDIR` 指向仓库外的临时目录，在已安装项目依赖的 Python 环境中从仓库根目录运行。
脚本会创建不存在的父目录，拒绝写入仓库目录，也不会覆盖已有文件。

```bash
python examples/page_rotation/generate_sample.py \
  "${TMPDIR:?请先将 TMPDIR 指向仓库外的临时目录}/page_rotation_sample.pdf"
```

脚本使用项目依赖的 PyMuPDF 和内置 Helvetica 字体，并会自动创建输出路径的父目录。
生成的 PDF 只包含合成标签，不含真实数据；建议将它留在 `TMPDIR`，不要把二进制样例加入仓库。

## 在网页中验证

启动 `pdfquay serve` 后，在浏览器选择“旋转页面”，上传生成的
`$TMPDIR/page_rotation_sample.pdf`，填写页码范围 `1,3-5`，选择顺时针 90°，然后点击“下载旋转后的 PDF”。
下载结果应有五页，页面标记按原页序排列，逐页旋转角度应为
`[90, 90, 90, 180, 90]`。未选中的第 2 页仍为源文件的 90°，页面标记和可搜索文本应完整保留。

页面上的 `SOURCE-ROTATION` 标签记录生成时的角度。请通过下载后的页面方向或 PDF 的旋转属性核对结果。

也可以选择 `2,4` 和 90°，此时只有已有旋转的两页会再增加 90°，结果旋转值为
`[0, 180, 0, 180, 0]`。用 PDF 阅读器打开下载结果，或搜索
`PDFQUAY-SELECTED-ROTATION-PAGE-1` 至 `PAGE-5`，可以确认结果仍可阅读且页序没有变化。
