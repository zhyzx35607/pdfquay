# pdfquay

pdfquay 是一款在本机运行的 PDF 工具。它可以按页码范围拆分 PDF、添加页码，以及编辑章节书签。文件由本机服务处理，不需要注册或上传到云端，导出的文件会另存为新文件。

## 功能

- **按页码范围拆分：**输入多个页码或连续页码范围，每个逗号分隔的项目生成一个 PDF。
- **页码：**在页脚左侧、居中或右侧添加纯数字，或“当前页/总页数”，可设置起始编号并跳过封面。
- **章节书签：**读取和编辑 PDF 中已有的书签，新增、改名、删除、排序和调整两级目录。
- **页面预览：**在导出前切换页面检查实际效果。
- **本机处理：**网页服务默认只监听 `127.0.0.1`，单个上传文件最大为 50 MiB。

## 安装与启动

需要 Python 3.10 或更新版本。以下命令会安装 Flask、PyMuPDF 和 pypdf。

```bash
git clone https://github.com/zhyzx35607/pdfquay.git
cd pdfquay
export TMPDIR="${TMPDIR:-/tmp}"
python3 -m venv "$TMPDIR/pdfquay-venv"
. "$TMPDIR/pdfquay-venv/bin/activate"
python -m pip install .
pdfquay serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。安装完成后，也可以直接运行 `pdfquay serve`，或运行 `python -m pdfquay serve`。

## 按页码范围拆分 PDF

1. 在浏览器中打开 pdfquay，切换到“拆分 PDF”工具。
2. 选择一个 PDF 文件。文件会上传到正在运行的本机服务，并读取页数。
3. 在范围输入框填写用逗号分隔的页码或连续范围，例如 `1-2,4,6-7`。页码从 1 开始，范围包含首尾页。
4. 点击拆分并下载。服务会返回一个 ZIP 压缩包，里面按输入顺序包含 `split-01.pdf`、`split-02.pdf` 等文件。

例如，`1-2,4,6-7` 会生成三个文件。

| 文件 | 页面 |
| --- | --- |
| `split-01.pdf` | 第 1–2 页 |
| `split-02.pdf` | 第 4 页 |
| `split-03.pdf` | 第 6–7 页 |

未出现在范围中的页面不会写入任何输出文件。每个输出文件会保留范围中页面的顺序，原始 PDF 不会被覆盖。

## 通过 HTTP API 拆分

网页端使用 `POST /api/split`。请求采用 `multipart/form-data`，字段为 `file` 和 `ranges`。成功响应的内容类型是 `application/zip`，下载文件名形如 `已拆分_<原文件名去掉扩展名>.zip`。

```bash
curl -f -X POST http://127.0.0.1:8000/api/split \
  -F 'file=@input.pdf' \
  -F 'ranges=1-2,4,6-7' \
  -o split.zip

unzip -l split.zip
unzip split.zip -d split-output
```

发生输入错误时，接口返回包含 `error` 字段的 JSON，并使用 4xx 状态码。

## 通过命令行拆分

安装后可运行以下命令，将每个逗号分隔的页码或范围写入一个单独的 PDF：

```bash
pdfquay split input.pdf --ranges "1-3, 5-6" -o split-output
```

输出目录不存在时会自动创建。目录中如已有本次生成所需的文件名，命令会报错以避免覆盖。

## 范围格式示例

| 输入 | 结果 |
| --- | --- |
| `1-8` | 生成一个包含第 1–8 页的 PDF |
| `1,2,3` | 生成三个各含一页的 PDF |
| `3,1-2` | 先输出第 3 页，再输出第 1–2 页 |

每个项目只能是一个正整数页码或一个升序范围，例如 `7` 或 `7-10`。页码不能为 0，不能倒序，也不能超过 PDF 总页数。至少要提供一个项目。

## 添加页码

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

总页数始终是原 PDF 的实际页数，包含封面。命令行不会覆盖已有输出文件，也不允许将输出指向原文件。

## 编辑章节书签

切换到“章节书签”工具并上传 PDF。可以新增或编辑两级书签，指定目标页，在预览中检查跳转位置，然后下载带书签的新 PDF。书签目标页从第 1 页开始，原始文件保持不变。

## 限制

- 只接受 PDF 文件，单个上传文件不能超过 50 MiB。
- 加密或需要密码的 PDF 暂不支持处理，请先解除密码保护。
- 范围页码使用从 1 开始的整数，首尾页都包含在范围内。无效格式、倒序范围和超出总页数的页码会被拒绝。
- 输出文件按 `split-01.pdf`、`split-02.pdf` 的顺序命名，并通过 ZIP 一次下载。
- 拆分与导出在服务进程所在的本机完成。服务默认只监听本机地址。

## 运行检查

```bash
python -m unittest discover -s tests -v
```

查看命令行帮助：

```bash
pdfquay --help
pdfquay number-pages --help
pdfquay split --help
```

## 许可

采用 [MIT 许可证](LICENSE)。
