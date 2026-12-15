const fileInput = document.querySelector("#file-input");
const uploadArea = document.querySelector("#upload-area");
const fileLabel = document.querySelector("#file-label");
const fileSubtitle = document.querySelector("#file-subtitle");
const pageWrap = document.querySelector("#page-wrap");
const pageCount = document.querySelector("#page-count");
const pageLabel = document.querySelector("#page-label");
const previewTitle = document.querySelector("#preview-title");
const previous = document.querySelector("#prev");
const next = document.querySelector("#next");
const download = document.querySelector("#download");
const addOutlineRoot = document.querySelector("#add-outline-root");
const saveOutline = document.querySelector("#save-outline");
const outlineList = document.querySelector("#outline-list");
const rangeSpec = document.querySelector("#range-spec");
const rangeCount = document.querySelector("#range-count");
const splitDownload = document.querySelector("#split-download");
const splitResult = document.querySelector("#split-result");
const splitResultCount = document.querySelector("#split-result-count");
const splitResultSummary = document.querySelector("#split-result-summary");
const splitFileList = document.querySelector("#split-file-list");
const splitResultDownload = document.querySelector("#split-result-download");
const splitCommand = document.querySelector("#split-command");
const copySplitCommand = document.querySelector("#copy-split-command");
const status = document.querySelector("#status");

let sourceFile = null;
let totalPages = 0;
let pageIndex = 0;
let activeTool = "numbers";
let outline = [];
let previewSequence = 0;
let previewTimer = null;
let previewUrl = null;
let splitZipUrl = null;
let splitZipName = "split.zip";
let fileLoadSequence = 0;
let splitRequestSequence = 0;
let splitInProgress = false;

function updatePager() {
  previous.disabled = !totalPages || pageIndex === 0;
  next.disabled = !totalPages || pageIndex + 1 >= totalPages;
}

function formData(includePage = false) {
  const data = new FormData();
  data.append("file", sourceFile);
  data.append("position", document.querySelector('input[name="position"]:checked').value);
  data.append("format", document.querySelector('input[name="format"]:checked').value);
  data.append("start", document.querySelector("#start").value);
  data.append("skip", activeTool === "numbers" ? document.querySelector("#skip").value : String(totalPages));
  if (includePage) data.append("page", String(pageIndex));
  return data;
}

function splitFormData(file = sourceFile, ranges = rangeSpec.value.trim()) {
  const data = new FormData();
  data.append("file", file);
  data.append("ranges", ranges);
  return data;
}

function parseRangeSpec(spec) {
  const pieces = String(spec || "").split(",").map((piece) => piece.trim());
  if (!spec || !pieces.length || pieces.some((piece) => !piece)) {
    throw new Error("请至少输入一个页码或页码范围。");
  }
  return pieces.map((piece) => {
    const match = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(piece);
    if (!match) {
      throw new Error(`无效的页码范围：${piece}。请使用 1、2-4 这样的格式。`);
    }
    const first = Number(match[1]);
    const last = Number(match[2] || match[1]);
    if (first < 1 || last < 1 || first > last) {
      throw new Error(`页码范围不能倒序：${piece}。`);
    }
    if (totalPages && last > totalPages) {
      throw new Error(`页码 ${last} 超出 PDF 的总页数 ${totalPages}。`);
    }
    return { label: piece, first, last };
  });
}

function splitCommandText() {
  const fileName = sourceFile ? sourceFile.name : "input.pdf";
  const ranges = rangeSpec.value.trim() || "1-3, 5-6";
  return `pdfquay split ${JSON.stringify(fileName)} --ranges ${JSON.stringify(ranges)} -o split-output`;
}

function clearSplitResult() {
  splitResult.hidden = true;
  splitResultCount.textContent = "";
  splitResultSummary.textContent = "";
  splitFileList.replaceChildren();
  splitResultDownload.disabled = true;
  if (splitZipUrl) {
    URL.revokeObjectURL(splitZipUrl);
    splitZipUrl = null;
  }
  splitZipName = "split.zip";
}

function updateSplitUi() {
  splitCommand.textContent = splitCommandText();
  const hasSource = Boolean(sourceFile && totalPages);
  copySplitCommand.disabled = !hasSource;
  if (!hasSource) {
    rangeCount.textContent = "选择文件后可查看总页数。";
    splitDownload.disabled = true;
    return;
  }
  try {
    const pieces = parseRangeSpec(rangeSpec.value.trim());
    const selectedPages = pieces.reduce((count, piece) => count + piece.last - piece.first + 1, 0);
    rangeCount.textContent = `${pieces.length} 个文件，共包含 ${selectedPages} 页（PDF 共 ${totalPages} 页）`;
    splitDownload.disabled = splitInProgress;
  } catch (error) {
    rangeCount.textContent = error.message;
    splitDownload.disabled = true;
  }
}

function triggerDownload(url, name) {
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
}

function renderSplitResult(pieces, zipUrl, zipName) {
  splitResult.hidden = false;
  splitResultCount.textContent = `${pieces.length} 个文件`;
  splitResultSummary.textContent = `输入范围：${pieces.map((piece) => piece.label).join(", ")}`;
  splitFileList.replaceChildren();
  pieces.forEach((piece, index) => {
    const item = document.createElement("li");
    const name = document.createElement("strong");
    name.textContent = `split-${String(index + 1).padStart(2, "0")}.pdf`;
    const detail = document.createElement("span");
    detail.textContent = `第 ${piece.label} 页`;
    item.append(name, detail);
    splitFileList.append(item);
  });
  splitZipUrl = zipUrl;
  splitZipName = zipName;
  splitResultDownload.disabled = false;
}

function responseDownloadName(response) {
  const disposition = response.headers.get("Content-Disposition") || "";
  const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encodedName) {
    try {
      return decodeURIComponent(encodedName);
    } catch {
      // Fall through to the regular filename or a safe default.
    }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] || "split.zip";
}

function setEmpty(message, detail = "") {
  pageWrap.replaceChildren();
  const empty = document.createElement("div");
  empty.className = "empty-state";
  const icon = document.createElement("span");
  icon.className = "empty-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = "▤";
  const title = document.createElement("strong");
  title.textContent = message;
  empty.append(icon, title);
  if (detail) {
    const note = document.createElement("span");
    note.textContent = detail;
    empty.append(note);
  }
  pageWrap.append(empty);
}

function readError(response, fallback) {
  return response.json().then((body) => {
    throw new Error(body.error || fallback);
  });
}

function normalizeOutline(items) {
  return (Array.isArray(items) ? items : []).map((item) => ({
    title: String(item.title || ""),
    page: Number(item.page) || 1,
    children: (Array.isArray(item.children) ? item.children : []).map((child) => ({
      title: String(child.title || ""),
      page: Number(child.page) || 1,
      children: [],
    })),
  }));
}

async function loadOutline(file) {
  const data = new FormData();
  data.append("file", file);
  const response = await fetch("/api/outline", { method: "POST", body: data });
  if (!response.ok) return readError(response, "无法读取 PDF 书签。");
  const result = await response.json();
  return normalizeOutline(result.outline);
}

async function loadFile(file) {
  if (!file) return;
  if (!(file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"))) {
    status.textContent = "请选择 PDF 文件。";
    return;
  }
  if (file.size > 50 * 1024 * 1024) {
    status.textContent = "文件超过 50 MiB 上传限制。";
    return;
  }
  const loadSequence = ++fileLoadSequence;
  splitRequestSequence += 1;
  splitInProgress = false;
  clearSplitResult();
  clearTimeout(previewTimer);
  previewSequence += 1;
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  sourceFile = file;
  outline = [];
  totalPages = 0;
  pageIndex = 0;
  fileLabel.textContent = file.name;
  fileSubtitle.textContent = (file.size / 1024 / 1024).toFixed(2) + " MiB";
  pageCount.textContent = "读取中";
  rangeCount.textContent = "正在读取 PDF 页数…";
  download.disabled = true;
  addOutlineRoot.disabled = true;
  saveOutline.disabled = true;
  splitDownload.disabled = true;
  copySplitCommand.disabled = true;
  renderOutline();
  updatePager();
  setEmpty("正在读取 PDF", "请稍候");
  status.textContent = "正在读取页面信息…";
  try {
    const response = await fetch("/api/info", { method: "POST", body: formData() });
    if (loadSequence !== fileLoadSequence) return;
    if (!response.ok) return await readError(response, "无法读取这个 PDF。");
    const result = await response.json();
    if (loadSequence !== fileLoadSequence) return;
    totalPages = result.pages;
    if (!totalPages) throw new Error("该 PDF 没有页面。");
    pageCount.textContent = totalPages + " 页";
    updateSplitUi();
    pageLabel.textContent = "第 1 页，共 " + totalPages + " 页";
    download.disabled = false;
    addOutlineRoot.disabled = false;
    saveOutline.disabled = false;
    updatePager();
    status.textContent = "PDF 已就绪，正在生成预览…";
    renderPreview();
    let outlineError = "";
    try {
      outline = await loadOutline(file);
    } catch (error) {
      outline = [];
      addOutlineRoot.disabled = true;
      saveOutline.disabled = true;
      outlineError = `无法读取现有书签（${error.message}），页码和拆分功能仍可使用。`;
    }
    if (loadSequence !== fileLoadSequence) return;
    renderOutline();
    updateSplitUi();
    const existing = outline.length;
    status.textContent = outlineError || (existing
      ? "已读取 " + existing + " 个一级书签，可直接编辑。"
      : "PDF 已就绪，可添加章节书签。");
  } catch (error) {
    if (loadSequence !== fileLoadSequence) return;
    totalPages = 0;
    pageCount.textContent = "无法读取";
    addOutlineRoot.disabled = true;
    saveOutline.disabled = true;
    updateSplitUi();
    setEmpty("无法读取这个 PDF", "请检查文件是否完整且未加密");
    status.textContent = error.message;
  }
}

async function renderPreview() {
  if (!sourceFile || !totalPages) return;
  updatePager();
  const sequence = ++previewSequence;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  setEmpty("正在生成预览", "第 " + (pageIndex + 1) + " 页");
  const data = formData(true);
  try {
    const response = await fetch("/api/preview", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "预览生成失败。");
    const image = await response.blob();
    if (sequence !== previewSequence) return;
    previewUrl = URL.createObjectURL(image);
    const previewImage = document.createElement("img");
    previewImage.className = "preview-image";
    previewImage.alt = "第 " + (pageIndex + 1) + " 页预览";
    previewImage.src = previewUrl;
    pageWrap.replaceChildren(previewImage);
    pageLabel.textContent = "第 " + (pageIndex + 1) + " 页，共 " + totalPages + " 页";
    if (activeTool === "outline") {
      status.textContent = "已定位到第 " + (pageIndex + 1) + " 页，可将书签指向此页。";
    } else if (activeTool === "split") {
      status.textContent = "正在预览原始 PDF 第 " + (pageIndex + 1) + " 页。";
    } else {
      status.textContent = pageIndex < Number(document.querySelector("#skip").value)
        ? "当前显示的是跳过页，此页不会添加页码。"
        : "预览已更新，可继续调整或下载。";
    }
  } catch (error) {
    if (sequence !== previewSequence) return;
    setEmpty("预览暂不可用", error.message);
    status.textContent = error.message;
  }
}

function schedulePreview() {
  if (!sourceFile || !totalPages) return;
  const start = document.querySelector("#start");
  const skip = document.querySelector("#skip");
  if (!start.value || !skip.value || !Number.isInteger(Number(start.value)) || !Number.isInteger(Number(skip.value))) {
    status.textContent = "起始编号和跳过页数须为整数。";
    return;
  }
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreview, 180);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function pathParts(path) {
  return path.split(".").map(Number);
}

function getNode(path) {
  const parts = pathParts(path);
  return parts.length === 1 ? outline[parts[0]] : outline[parts[0]]?.children[parts[1]];
}

function actionButton(action, path, label, disabled = false, icon = "") {
  return `<button class="outline-control" type="button" data-action="${action}" data-path="${path}" aria-label="${label}" title="${label}"${disabled ? " disabled" : ""}>${icon || label}</button>`;
}

function renderEntry(item, path, level, position, count) {
  const page = Number.isInteger(Number(item.page)) ? Number(item.page) : 1;
  const children = level === 1 ? item.children.map((child, index) => renderEntry(child, `${path}.${index}`, 2, index, item.children.length)).join("") : "";
  const controls = [
    actionButton("up", path, "上移", position === 0, "↑"),
    actionButton("down", path, "下移", position === count - 1, "↓"),
  ];
  if (level === 1) controls.push(actionButton("indent", path, "设为二级", position === 0, "→"));
  else controls.push(actionButton("outdent", path, "提升为一级", false, "←"));
  if (level === 1) controls.push(actionButton("add-child", path, "新增二级书签", false, "＋"));
  controls.push(actionButton("delete", path, "删除书签", false, "×"));
  return `<li class="outline-entry level-${level}">
    <div class="outline-row">
      <button class="outline-target" type="button" data-action="jump" data-path="${path}" title="跳转到第 ${page} 页"><span class="outline-level">${level === 1 ? "一级" : "二级"}</span><strong>${escapeHtml(item.title)}</strong><span>第 ${page} 页</span></button>
      <label class="outline-input title-input"><span>标题</span><input type="text" value="${escapeHtml(item.title)}" data-edit="title" data-path="${path}" aria-label="书签标题"></label>
      <label class="outline-input page-input"><span>页码</span><input type="number" min="1" max="${totalPages}" step="1" value="${page}" data-edit="page" data-path="${path}" aria-label="书签目标页"></label>
      <div class="outline-controls">${controls.join("")}</div>
    </div>${children ? `<ol class="outline-children">${children}</ol>` : ""}
  </li>`;
}

function renderOutline() {
  addOutlineRoot.disabled = !sourceFile || !totalPages;
  saveOutline.disabled = !sourceFile || !totalPages;
  if (!outline.length) {
    outlineList.innerHTML = '<p class="outline-empty">还没有章节书签。可从当前预览页新增一级书签。</p>';
    return;
  }
  outlineList.innerHTML = `<ol class="outline-tree">${outline.map((item, index) => renderEntry(item, String(index), 1, index, outline.length)).join("")}</ol>`;
}

function setTool(tool) {
  activeTool = tool;
  document.querySelectorAll(".tool-tab").forEach((button) => {
    const active = button.dataset.tool === tool;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll("[data-tool-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.toolPanel !== tool;
  });
  if (tool === "outline") previewTitle.textContent = "检查章节目标页";
  else if (tool === "split") previewTitle.textContent = "预览原始 PDF";
  else previewTitle.textContent = "检查页码位置";
  if (sourceFile) renderPreview();
}

function siblingCollection(path) {
  const parts = pathParts(path);
  return parts.length === 1 ? outline : outline[parts[0]].children;
}

fileInput.addEventListener("change", () => loadFile(fileInput.files[0]));
uploadArea.addEventListener("dragover", (event) => {
  event.preventDefault();
  uploadArea.classList.add("dragging");
});
uploadArea.addEventListener("dragleave", () => uploadArea.classList.remove("dragging"));
uploadArea.addEventListener("drop", (event) => {
  event.preventDefault();
  uploadArea.classList.remove("dragging");
  loadFile(event.dataTransfer.files[0]);
});

document.querySelectorAll(".tool-tab").forEach((button) => {
  button.addEventListener("click", () => setTool(button.dataset.tool));
});

rangeSpec.addEventListener("input", () => {
  splitRequestSequence += 1;
  splitInProgress = false;
  clearSplitResult();
  updateSplitUi();
});

splitDownload.addEventListener("click", async () => {
  if (!sourceFile || !totalPages || splitDownload.disabled) return;
  const file = sourceFile;
  const ranges = rangeSpec.value.trim();
  const requestSequence = ++splitRequestSequence;
  const pieces = parseRangeSpec(ranges);
  splitInProgress = true;
  clearSplitResult();
  updateSplitUi();
  status.textContent = "正在拆分 PDF 并生成 ZIP…";
  try {
    const response = await fetch("/api/split", {
      method: "POST",
      body: splitFormData(file, ranges),
    });
    if (requestSequence !== splitRequestSequence) return;
    if (!response.ok) return await readError(response, "PDF 拆分失败。");
    const zip = await response.blob();
    if (requestSequence !== splitRequestSequence || sourceFile !== file) return;
    const zipUrl = URL.createObjectURL(zip);
    const zipName = responseDownloadName(response);
    renderSplitResult(pieces, zipUrl, zipName);
    triggerDownload(zipUrl, zipName);
    status.textContent = "已生成并下载拆分 ZIP，原文件保持不变。";
  } catch (error) {
    if (requestSequence === splitRequestSequence) status.textContent = error.message;
  } finally {
    if (requestSequence === splitRequestSequence) {
      splitInProgress = false;
      updateSplitUi();
    }
  }
});

splitResultDownload.addEventListener("click", () => {
  if (splitZipUrl) triggerDownload(splitZipUrl, splitZipName);
});

copySplitCommand.addEventListener("click", async () => {
  if (!sourceFile) return;
  try {
    await navigator.clipboard.writeText(splitCommandText());
    copySplitCommand.textContent = "已复制";
    status.textContent = "命令行示例已复制。";
    setTimeout(() => { copySplitCommand.textContent = "复制"; }, 1400);
  } catch {
    status.textContent = "无法访问剪贴板，请手动复制命令行示例。";
  }
});

document.querySelectorAll('input[name="position"], input[name="format"]').forEach((input) => {
  input.addEventListener("change", schedulePreview);
});
document.querySelectorAll("#start, #skip").forEach((input) => {
  input.addEventListener("input", schedulePreview);
});
previous.addEventListener("click", () => {
  if (pageIndex > 0) {
    pageIndex -= 1;
    updatePager();
    schedulePreview();
  }
});
next.addEventListener("click", () => {
  if (pageIndex + 1 < totalPages) {
    pageIndex += 1;
    updatePager();
    schedulePreview();
  }
});

addOutlineRoot.addEventListener("click", () => {
  if (!sourceFile) return;
  outline.push({ title: `第 ${outline.length + 1} 章`, page: pageIndex + 1, children: [] });
  renderOutline();
  status.textContent = "已新增一级书签，请编辑标题和目标页。";
});

outlineList.addEventListener("input", (event) => {
  const input = event.target.closest("[data-edit]");
  if (!input) return;
  const item = getNode(input.dataset.path);
  if (!item) return;
  item[input.dataset.edit] = input.value;
});

outlineList.addEventListener("change", (event) => {
  const input = event.target.closest("[data-edit]");
  if (!input) return;
  const item = getNode(input.dataset.path);
  if (!item) return;
  if (input.dataset.edit === "page") {
    const page = Number(input.value);
    if (!Number.isInteger(page) || page < 1 || page > totalPages) {
      status.textContent = `页码须在 1 到 ${totalPages} 之间。`;
      renderOutline();
      return;
    }
    item.page = page;
  } else {
    item.title = input.value;
  }
  renderOutline();
});

outlineList.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button || button.disabled) return;
  const { action, path } = button.dataset;
  const parts = pathParts(path);
  const item = getNode(path);
  if (action === "jump") {
    const page = Number(item.page);
    if (!Number.isInteger(page) || page < 1 || page > totalPages) {
      status.textContent = `页码须在 1 到 ${totalPages} 之间。`;
      return;
    }
    pageIndex = page - 1;
    updatePager();
    renderPreview();
    return;
  }
  if (action === "delete") {
    siblingCollection(path).splice(parts.at(-1), 1);
  } else if (action === "add-child") {
    item.children.push({ title: `新小节 ${item.children.length + 1}`, page: pageIndex + 1, children: [] });
  } else if (action === "indent") {
    const moved = outline.splice(parts[0], 1)[0];
    outline[parts[0] - 1].children.push(moved);
  } else if (action === "outdent") {
    const [moved] = outline[parts[0]].children.splice(parts[1], 1);
    outline.splice(parts[0] + 1, 0, moved);
  } else if (action === "up" || action === "down") {
    const siblings = siblingCollection(path);
    const from = parts.at(-1);
    const to = from + (action === "up" ? -1 : 1);
    [siblings[from], siblings[to]] = [siblings[to], siblings[from]];
  }
  renderOutline();
});

download.addEventListener("click", async () => {
  if (!sourceFile || !totalPages) return;
  download.disabled = true;
  status.textContent = "正在生成可下载文件…";
  try {
    const response = await fetch("/api/number-pages", { method: "POST", body: formData() });
    if (!response.ok) return await readError(response, "PDF 导出失败。");
    const pdf = await response.blob();
    const url = URL.createObjectURL(pdf);
    const link = document.createElement("a");
    link.href = url;
    link.download = "已编号_" + sourceFile.name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = "已下载带页码的 PDF，原文件保持不变。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    download.disabled = false;
  }
});

saveOutline.addEventListener("click", async () => {
  if (!sourceFile || !totalPages) return;
  const isValid = outline.every((entry) => {
    const validEntry = entry.title.trim() && Number.isInteger(Number(entry.page)) && Number(entry.page) >= 1 && Number(entry.page) <= totalPages;
    return validEntry && entry.children.every((child) => child.title.trim() && Number.isInteger(Number(child.page)) && Number(child.page) >= 1 && Number(child.page) <= totalPages);
  });
  if (!isValid) {
    status.textContent = `请填写书签标题，并确保页码在 1 到 ${totalPages} 之间。`;
    return;
  }
  saveOutline.disabled = true;
  status.textContent = "正在写入书签并生成 PDF…";
  try {
    const data = new FormData();
    data.append("file", sourceFile);
    data.append("outline", JSON.stringify(outline));
    const response = await fetch("/api/outline/download", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "书签 PDF 导出失败。");
    const pdf = await response.blob();
    const url = URL.createObjectURL(pdf);
    const link = document.createElement("a");
    link.href = url;
    link.download = "已添加章节书签_" + sourceFile.name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = "已下载带章节书签的 PDF，原文件保持不变。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    saveOutline.disabled = false;
  }
});
