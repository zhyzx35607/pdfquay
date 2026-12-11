# pdfquay

pdfquay 是一个在本机运行的 PDF 页面整理工具。它提供命令行和浏览器界面，用于合并 PDF、按页提取、按范围拆分，以及旋转选定页面。工具处理已有 PDF，不生成新文档内容，也不需要云端账户。

## 一键启动

安装 [uv](https://docs.astral.sh/uv/) 后，在终端运行：

```bash
uvx --from git+https://github.com/zhyzx35607/pdfquay pdfquay serve
```

服务默认仅监听本机地址 `127.0.0.1`。启动后，在浏览器打开终端显示的本地网址即可使用。网页脚本和样式随程序内置，不依赖外部网页资源或云端处理接口。

如需指定监听地址和端口：

```bash
uvx --from git+https://github.com/zhyzx35607/pdfquay pdfquay serve --host 127.0.0.1 --port 8765
```

## 持久安装

使用 uv 将 pdfquay 安装为命令行工具：

```bash
uv tool install --from git+https://github.com/zhyzx35607/pdfquay pdfquay
pdfquay serve
```

完成安装后，可直接使用 `pdfquay` 命令运行网页服务或处理文件。

## 命令行

页码从 `1` 开始。范围使用连字符表示，多个页面或范围使用逗号分隔。提取页码会按照命令中给定的顺序写入结果，因此 `3,1` 会先输出原文件第 3 页，再输出第 1 页。

合并多个 PDF，输入文件顺序即合并顺序：

```bash
pdfquay merge -o merged.pdf first.pdf second.pdf third.pdf
```

按指定顺序提取页面：

```bash
pdfquay extract source.pdf -o selected.pdf --pages '3,1,5-7'
```

按页码范围拆分，范围之间以逗号分隔，每个范围生成一个 PDF：

```bash
pdfquay split source.pdf -o split-pages --ranges '1-2,3-5,6'
```

旋转指定页面，角度支持 `90`、`180` 或 `270`，按顺时针方向计算：

```bash
pdfquay rotate source.pdf -o rotated.pdf --pages '1,3-4' --angle 90
```

生成带有不同页面文字标记的三页演示 PDF：

```bash
pdfquay demo -o demo.pdf
```

以上输出路径应指向新的文件或目录。处理不会有意修改输入文件。

## 浏览器操作

运行 `pdfquay serve` 后，在本机浏览器中选择要处理的 PDF。合并操作会显示各文件名和页数，可调整文件顺序后生成并下载结果。提取、拆分和旋转操作会让你填写页码或角度，并在开始处理前显示输出页序和页数。拆分结果以 ZIP 文件下载。

页面中的演示 PDF 可直接生成或下载后用于试操作，无需从其他网站获取样例文件。文件选择、调整顺序、处理与结果下载均在本机网页和本地服务之间完成。

## 文件处理边界

- 输入须为可读取的 PDF。加密文件、损坏文件和非 PDF 输入无法处理，程序会报告错误。
- 本工具针对已有 PDF 页面，不提供文档生成、扫描件 OCR、文字识别、PDF 压缩或云端协作功能。
- 页面旋转只调整页面方向信息，不改变页面内容本身。
- 网页服务默认只绑定 `127.0.0.1`。网页资源内嵌于程序，不请求外部网页资源或云端处理服务。
- 网页请求使用的临时处理文件会在本次处理结束后清理。命令行输出文件会保留在你指定的位置。

## 依赖与许可证

pdfquay 使用 Python 软件包运行，安装时会一并安装所需依赖。项目以 MIT 许可证发布，许可证全文见 [LICENSE](LICENSE)。
