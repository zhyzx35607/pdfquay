"""内嵌资源的本地 PDF 工作台。"""

from __future__ import annotations

import json
import re
import socket
import tempfile
import zipfile
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

from pdfquay.core import (
    create_demo_pdf,
    extract_pages,
    merge_pdfs,
    parse_page_ranges,
    pdf_page_count,
    rotate_pdf,
    split_pdf,
)

_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>PDFQuay 本地 PDF 工作台</title>
  <style>
    :root {
      color-scheme: light;
      font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
      color: #202b31;
      background: #f4f6f5;
    }
    * { box-sizing: border-box; }
    body { margin: 0; }
    header {
      background: #163b3a;
      color: white;
      padding: 28px max(24px, calc((100% - 960px) / 2));
    }
    header h1 { margin: 0 0 8px; font-size: 25px; }
    header p { margin: 0; color: #d6e8e2; }
    main { width: min(960px, calc(100% - 32px)); margin: 28px auto 56px; }
    .privacy {
      background: #e7f1ed;
      border-left: 4px solid #43836e;
      padding: 12px 16px;
      margin-bottom: 20px;
      line-height: 1.55;
    }
    nav { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
    button, .button {
      border: 0;
      border-radius: 7px;
      padding: 10px 15px;
      font: inherit;
      cursor: pointer;
    }
    nav button { background: #e0e7e4; color: #28413b; }
    nav button[aria-selected="true"] { background: #245e52; color: white; }
    .panel {
      display: none;
      background: white;
      border: 1px solid #dce4e0;
      border-radius: 12px;
      padding: 22px;
      box-shadow: 0 5px 20px #173a3010;
    }
    .panel.active { display: block; }
    h2 { font-size: 20px; margin: 0 0 6px; }
    .hint { color: #5c6b66; margin: 0 0 18px; line-height: 1.5; }
    label { display: block; font-weight: 600; margin: 18px 0 7px; }
    input[type="file"], input[type="text"], select {
      width: 100%;
      border: 1px solid #c8d3ce;
      border-radius: 7px;
      padding: 11px;
      font: inherit;
      background: white;
    }
    input[type="file"] { padding: 9px; }
    .file-list { list-style: none; padding: 0; margin: 12px 0; }
    .file-list li {
      display: flex;
      gap: 10px;
      align-items: center;
      border: 1px solid #e1e8e4;
      border-radius: 8px;
      padding: 10px;
      margin: 7px 0;
    }
    .file-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .file-meta { display: block; color: #65736d; font-size: 13px; margin-top: 3px; }
    .move { background: #edf2ef; padding: 7px 10px; }
    .preview {
      background: #f3f7f5;
      border-radius: 7px;
      padding: 12px 14px;
      margin: 16px 0;
      white-space: pre-wrap;
      line-height: 1.55;
    }
    .primary { background: #245e52; color: white; font-weight: 650; }
    .primary:disabled { opacity: .55; cursor: wait; }
    .status { min-height: 24px; margin: 12px 0 0; color: #8b3d2f; }
    .demo { display: inline-block; margin-top: 16px; color: #245e52; }
    .form-row { display: grid; grid-template-columns: 1fr 180px; gap: 16px; }
    @media (max-width: 600px) {
      header { padding: 22px 18px; }
      .panel { padding: 17px; }
      .file-list li { flex-wrap: wrap; }
      .form-row { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header>
    <h1>PDFQuay 本地 PDF 工作台</h1>
    <p>合并、提取、拆分与旋转页面，整理结果后直接下载。</p>
  </header>
  <main>
    <div class="privacy">
      文件仅发送到当前电脑上的本地服务处理，任务结束后临时文件会自动清理。
      支持未加密、结构完整的 PDF。
    </div>
    <nav aria-label="PDF 操作">
      <button type="button" data-tab="merge" aria-selected="true">合并</button>
      <button type="button" data-tab="extract" aria-selected="false">提取页面</button>
      <button type="button" data-tab="split" aria-selected="false">按范围拆分</button>
      <button type="button" data-tab="rotate" aria-selected="false">旋转页面</button>
    </nav>
    <section id="merge" class="panel active">
      <h2>合并 PDF</h2>
      <p class="hint">选择多个文件后可调整顺序。原始文件不会被覆盖。</p>
      <label for="merge-files">选择 PDF 文件</label>
      <input id="merge-files" type="file" accept="application/pdf,.pdf" multiple>
      <ul id="merge-list" class="file-list"></ul>
      <div id="merge-preview" class="preview">请先选择 PDF 文件。</div>
      <button id="merge-run" class="primary" type="button">合并并下载</button>
      <p id="merge-status" class="status" role="status"></p>
    </section>
    <section id="extract" class="panel">
      <h2>提取页面</h2>
      <p class="hint">按页码顺序提取，支持 1-based 页码、范围和逗号分隔，例如 3,1,4-5。</p>
      <label for="extract-file">选择 PDF 文件</label>
      <input id="extract-file" type="file" accept="application/pdf,.pdf">
      <label for="extract-pages">页码或范围</label>
      <input id="extract-pages" type="text" placeholder="例如 3,1,4-5">
      <div id="extract-preview" class="preview">请先选择 PDF 文件。</div>
      <button id="extract-run" class="primary" type="button">提取并下载</button>
      <p id="extract-status" class="status" role="status"></p>
    </section>
    <section id="split" class="panel">
      <h2>按范围拆分</h2>
      <p class="hint">用逗号分隔每个输出文件的页码范围，例如 1-2,3-5 会生成两个 PDF。</p>
      <label for="split-file">选择 PDF 文件</label>
      <input id="split-file" type="file" accept="application/pdf,.pdf">
      <label for="split-ranges">拆分范围</label>
      <input id="split-ranges" type="text" placeholder="例如 1-2,3-5">
      <div id="split-preview" class="preview">请先选择 PDF 文件。</div>
      <button id="split-run" class="primary" type="button">拆分并下载 ZIP</button>
      <p id="split-status" class="status" role="status"></p>
    </section>
    <section id="rotate" class="panel">
      <h2>旋转页面</h2>
      <p class="hint">仅旋转所选页面，其他页面保持原方向。</p>
      <label for="rotate-file">选择 PDF 文件</label>
      <input id="rotate-file" type="file" accept="application/pdf,.pdf">
      <div class="form-row">
        <div>
          <label for="rotate-pages">页码或范围</label>
          <input id="rotate-pages" type="text" placeholder="例如 2-4">
        </div>
        <div>
          <label for="rotate-angle">旋转方向</label>
          <select id="rotate-angle">
            <option value="90">顺时针 90°</option>
            <option value="180">顺时针 180°</option>
            <option value="270">顺时针 270°</option>
          </select>
        </div>
      </div>
      <div id="rotate-preview" class="preview">请先选择 PDF 文件。</div>
      <button id="rotate-run" class="primary" type="button">旋转并下载</button>
      <p id="rotate-status" class="status" role="status"></p>
    </section>
    <a class="demo" href="/api/demo">下载三页演示 PDF</a>
  </main>
  <script>
    const byId = (id) => document.getElementById(id);
    const state = { merge: [], extract: null, split: null, rotate: null };
    const tabs = [...document.querySelectorAll('[data-tab]')];
    tabs.forEach((tab) => tab.addEventListener('click', () => {
      tabs.forEach((item) => item.setAttribute('aria-selected', String(item === tab)));
      document.querySelectorAll('.panel').forEach((panel) =>
        panel.classList.toggle('active', panel.id === tab.dataset.tab)
      );
    }));

    async function inspect(files) {
      const form = new FormData();
      files.forEach((file) => form.append('files[]', file, file.name));
      const response = await fetch('/api/inspect', { method: 'POST', body: form });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || '无法读取 PDF。');
      return data.files;
    }

    function parsePages(spec, count) {
      const pages = [];
      for (const item of spec.split(',').map((part) => part.trim())) {
        if (!item) throw new Error('请填写页码或范围。');
        const match = item.match(/^(\d+)(?:\s*-\s*(\d+))?$/);
        if (!match) throw new Error(`页码格式不正确：${item}`);
        const first = Number(match[1]);
        const last = match[2] ? Number(match[2]) : first;
        if (first < 1 || last < first || last > count) {
          throw new Error(`页码范围 ${item} 超出 1-${count} 页。`);
        }
        for (let page = first; page <= last; page += 1) pages.push(page);
      }
      if (!pages.length) throw new Error('请填写页码或范围。');
      return pages;
    }

    function showError(id, error) { byId(id).textContent = error.message; }
    function setStatus(id, message, isError = false) {
      const node = byId(id);
      node.textContent = message;
      node.style.color = isError ? '#8b3d2f' : '#245e52';
    }

    byId('merge-files').addEventListener('change', async (event) => {
      const files = [...event.target.files];
      byId('merge-preview').textContent = '正在读取文件信息…';
      try {
        const info = await inspect(files);
        state.merge = files.map((file, index) => ({ file, ...info[index] }));
        renderMerge();
      } catch (error) { state.merge = []; byId('merge-preview').textContent = error.message; }
    });

    function renderMerge() {
      const list = byId('merge-list');
      list.replaceChildren();
      state.merge.forEach((item, index) => {
        const row = document.createElement('li');
        const name = document.createElement('span');
        name.className = 'file-name';
        name.textContent = item.name;
        const meta = document.createElement('span');
        meta.className = 'file-meta';
        meta.textContent = `${item.pages} 页`;
        name.append(meta);
        const up = document.createElement('button');
        up.className = 'move';
        up.type = 'button';
        up.textContent = '上移';
        up.disabled = index === 0;
        up.setAttribute('aria-label', `将 ${item.name} 上移`);
        up.addEventListener('click', () => {
          [state.merge[index - 1], state.merge[index]] = [
            state.merge[index],
            state.merge[index - 1],
          ];
          renderMerge();
        });
        const down = document.createElement('button');
        down.className = 'move';
        down.type = 'button';
        down.textContent = '下移';
        down.disabled = index === state.merge.length - 1;
        down.setAttribute('aria-label', `将 ${item.name} 下移`);
        down.addEventListener('click', () => {
          [state.merge[index + 1], state.merge[index]] = [
            state.merge[index],
            state.merge[index + 1],
          ];
          renderMerge();
        });
        row.append(name, up, down);
        list.append(row);
      });
      if (!state.merge.length) {
        byId('merge-preview').textContent = '请先选择 PDF 文件。';
        return;
      }
      const total = state.merge.reduce((sum, file) => sum + file.pages, 0);
      const order = state.merge.map((file) => `${file.name}（${file.pages} 页）`).join(' → ');
      byId('merge-preview').textContent = `输出页序：${order}\n总计 ${total} 页。`;
    }

    async function selectSingle(mode) {
      const file = byId(`${mode}-file`).files[0];
      state[mode] = null;
      if (!file) { updatePreview(mode); return; }
      byId(`${mode}-preview`).textContent = '正在读取文件信息…';
      try {
        const [info] = await inspect([file]);
        state[mode] = { file, ...info };
        updatePreview(mode);
      } catch (error) { byId(`${mode}-preview`).textContent = error.message; }
    }

    function updatePreview(mode) {
      const item = state[mode];
      const preview = byId(`${mode}-preview`);
      if (!item) { preview.textContent = '请先选择 PDF 文件。'; return; }
      try {
        const spec = mode === 'split' ? byId('split-ranges').value : byId(`${mode}-pages`).value;
        if (!spec.trim()) {
          preview.textContent = `${item.name}，共 ${item.pages} 页。填写页码后将显示输出预览。`;
          return;
        }
        if (mode === 'split') {
          const groups = spec.split(',').map((range) => parsePages(range.trim(), item.pages));
          const groupPreviews = groups.map((pages, index) =>
            `第 ${index + 1} 个 PDF：第 ${pages.join('、')} 页，共 ${pages.length} 页`
          );
          preview.textContent =
            `输出预览：\n${groupPreviews.join('\n')}\n来源文件共 ${item.pages} 页。`;
          return;
        }
        const pages = parsePages(spec, item.pages);
        if (mode === 'extract') {
          preview.textContent = `输出页序：第 ${pages.join('、')} 页\n共 ${pages.length} 页。`;
        } else {
          preview.textContent =
            `输出仍为 ${item.pages} 页，将按顺时针 ${byId('rotate-angle').value}° ` +
            `旋转第 ${pages.join('、')} 页。`;
        }
      } catch (error) { preview.textContent = error.message; }
    }

    for (const mode of ['extract', 'split', 'rotate']) {
      byId(`${mode}-file`).addEventListener('change', () => selectSingle(mode));
      const field = mode === 'split' ? 'split-ranges' : `${mode}-pages`;
      byId(field).addEventListener('input', () => updatePreview(mode));
    }
    byId('rotate-angle').addEventListener('change', () => updatePreview('rotate'));

    async function downloadRequest(path, form, filename, button, statusId) {
      button.disabled = true;
      setStatus(statusId, '正在处理…');
      try {
        const response = await fetch(path, { method: 'POST', body: form });
        if (!response.ok) {
          const data = await response.json();
          throw new Error(data.error || '处理失败。');
        }
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url; link.download = filename; link.click();
        URL.revokeObjectURL(url);
        setStatus(statusId, '处理完成，下载已开始。');
      } catch (error) { setStatus(statusId, error.message, true); }
      finally { button.disabled = false; }
    }

    byId('merge-run').addEventListener('click', () => {
      if (!state.merge.length) { setStatus('merge-status', '请先选择 PDF 文件。', true); return; }
      const form = new FormData();
      state.merge.forEach((item) => form.append('files[]', item.file, item.file.name));
      downloadRequest('/api/merge', form, 'merged.pdf', byId('merge-run'), 'merge-status');
    });

    function singleRequest(mode, route, filename) {
      const item = state[mode];
      const status = `${mode}-status`;
      if (!item) { setStatus(status, '请先选择 PDF 文件。', true); return; }
      const form = new FormData();
      form.append('file', item.file, item.file.name);
      if (mode === 'split') form.append('ranges', byId('split-ranges').value);
      else form.append('pages', byId(`${mode}-pages`).value);
      if (mode === 'rotate') form.append('angle', byId('rotate-angle').value);
      downloadRequest(route, form, filename, byId(`${mode}-run`), status);
    }
    byId('extract-run').addEventListener('click', () =>
      singleRequest('extract', '/api/extract', 'extracted.pdf')
    );
    byId('split-run').addEventListener('click', () =>
      singleRequest('split', '/api/split', 'split-pages.zip')
    );
    byId('rotate-run').addEventListener('click', () =>
      singleRequest('rotate', '/api/rotate', 'rotated.pdf')
    );
  </script>
</body>
</html>"""


class _LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _Handler(BaseHTTPRequestHandler):
    server_version = "PDFQuay/1.0"

    def log_message(self, _format: str, *args: object) -> None:
        return

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", body)

    def _download(self, body: bytes, filename: str, content_type: str) -> None:
        fallback = re.sub(r"[^A-Za-z0-9._-]", "_", filename) or "download"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        disposition = (
            f"attachment; filename=\"{fallback}\"; "
            f"filename*=UTF-8''{quote(filename, safe='')}"
        )
        self.send_header("Content-Disposition", disposition)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_form(self, directory: Path) -> tuple[dict[str, str], list[tuple[str, Path, str]]]:
        if "multipart/form-data" not in self.headers.get("Content-Type", "").lower():
            raise ValueError("请求格式无效，请通过网页重新选择文件。")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("请求长度无效。") from exc
        if length <= 0:
            raise ValueError("请先选择 PDF 文件。")
        raw = self.rfile.read(length)
        message_headers = (
            b"Content-Type: "
            + self.headers["Content-Type"].encode("ascii")
            + b"\r\nMIME-Version: 1.0\r\n\r\n"
        )
        message = BytesParser(policy=policy.default).parsebytes(message_headers + raw)
        if not message.is_multipart():
            raise ValueError("无法读取上传内容。")
        fields: dict[str, str] = {}
        files: list[tuple[str, Path, str]] = []
        for index, part in enumerate(message.iter_parts()):
            name = part.get_param("name", header="content-disposition")
            if not name:
                continue
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if filename is not None:
                safe_name = Path(filename.replace("\\", "/")).name or f"upload-{index}.pdf"
                target = directory / f"{index}-{safe_name}"
                target.write_bytes(payload)
                files.append((name, target, safe_name))
            else:
                charset = part.get_content_charset() or "utf-8"
                fields[name] = payload.decode(charset, errors="replace")
        return fields, files

    def _files_for(self, files: list[tuple[str, Path, str]], field: str) -> list[tuple[Path, str]]:
        return [(path, name) for key, path, name in files if key == field]

    def _single_file(self, files: list[tuple[str, Path, str]]) -> tuple[Path, str]:
        uploaded = self._files_for(files, "file")
        if len(uploaded) != 1:
            raise ValueError("请只选择一个 PDF 文件。")
        return uploaded[0]

    def _post(self, route: str) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="pdfquay-") as temporary:
                directory = Path(temporary)
                fields, uploaded = self._read_form(directory)
                if route == "/api/inspect":
                    chosen = self._files_for(uploaded, "files[]") or self._files_for(
                        uploaded, "file"
                    )
                    if not chosen:
                        raise ValueError("请先选择 PDF 文件。")
                    info = []
                    for path, name in chosen:
                        info.append({"name": name, "pages": pdf_page_count(path)})
                    self._json(200, {"files": info})
                    return

                if route == "/api/merge":
                    chosen = self._files_for(uploaded, "files[]")
                    if not chosen:
                        raise ValueError("请选择至少一个 PDF 文件。")
                    output = directory / "merged.pdf"
                    merge_pdfs([path for path, _name in chosen], output)
                    body = output.read_bytes()
                    filename, content_type = "merged.pdf", "application/pdf"
                else:
                    source, source_name = self._single_file(uploaded)
                    if route == "/api/extract":
                        page_count = pdf_page_count(source)
                        pages = parse_page_ranges(fields.get("pages", ""), page_count)
                        output = directory / "extracted.pdf"
                        extract_pages(source, output, pages)
                        body = output.read_bytes()
                        filename, content_type = "extracted.pdf", "application/pdf"
                    elif route == "/api/rotate":
                        page_count = pdf_page_count(source)
                        pages = parse_page_ranges(fields.get("pages", ""), page_count)
                        try:
                            angle = int(fields.get("angle", ""))
                        except ValueError as exc:
                            raise ValueError("旋转角度必须为 90、180 或 270。") from exc
                        output = directory / "rotated.pdf"
                        rotate_pdf(source, output, pages, angle)
                        body = output.read_bytes()
                        filename, content_type = "rotated.pdf", "application/pdf"
                    elif route == "/api/split":
                        page_count = pdf_page_count(source)
                        range_spec = fields.get("ranges", "")
                        range_parts = [item.strip() for item in range_spec.split(",")]
                        if not range_spec.strip() or any(not item for item in range_parts):
                            raise ValueError("请填写至少一个拆分范围。")
                        groups = [
                            parse_page_ranges(item, page_count) for item in range_parts
                        ]
                        output_dir = directory / "pages"
                        paths = split_pdf(source, output_dir, groups)
                        zip_path = directory / "split-pages.zip"
                        with zipfile.ZipFile(
                            zip_path, "w", compression=zipfile.ZIP_DEFLATED
                        ) as archive:
                            for path in paths:
                                archive.write(path, arcname=path.name)
                        body = zip_path.read_bytes()
                        filename, content_type = "split-pages.zip", "application/zip"
                    else:
                        self._json(404, {"error": "找不到该处理接口。"})
                        return
                self._download(body, filename, content_type)
        except Exception as error:
            # pypdf exceptions vary by malformed input and become actionable input errors.
            message = str(error) or "PDF 处理失败，请检查文件是否损坏或受密码保护。"
            self._json(400, {"error": message})

    def do_GET(self) -> None:
        route = urlsplit(self.path).path
        if route == "/":
            self._send(200, "text/html; charset=utf-8", _PAGE.encode("utf-8"))
            return
        if route == "/api/demo":
            with tempfile.TemporaryDirectory(prefix="pdfquay-demo-") as temporary:
                path = Path(temporary) / "pdfquay-demo.pdf"
                create_demo_pdf(path)
                self._download(path.read_bytes(), "pdfquay-demo.pdf", "application/pdf")
            return
        self._json(404, {"error": "找不到该页面。"})

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        routes = {"/api/inspect", "/api/merge", "/api/extract", "/api/split", "/api/rotate"}
        if route not in routes:
            self._json(404, {"error": "找不到该处理接口。"})
            return
        self._post(route)


def _loopback_address(host: str) -> bool:
    try:
        addresses = socket.getaddrinfo(
            host, None, family=socket.AF_INET, type=socket.SOCK_STREAM
        )
        return bool(addresses) and all(address[4][0].startswith("127.") for address in addresses)
    except (OSError, IndexError):
        return False


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    """在本机启动 PDFQuay 网页工作台。"""
    if not _loopback_address(host):
        raise ValueError("PDFQuay 仅允许绑定本机回环地址，例如 127.0.0.1 或 localhost。")
    server = _LocalServer((host, port), _Handler)
    print(
        f"PDFQuay 已启动：http://{host}:{server.server_address[1]}/（按 Ctrl+C 停止）",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
