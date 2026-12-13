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
const pageSelection = document.querySelector("#page-selection");
const selectionError = document.querySelector("#selection-error");
const selectionCount = document.querySelector("#selection-count");
const selectionList = document.querySelector("#selection-list");
const extractDownload = document.querySelector("#extract-download");
const status = document.querySelector("#status");

let sourceFile = null;
let totalPages = 0;
let pageIndex = 0;
let activeTool = "numbers";
let outline = [];
let selectedPages = [];
let extractionPosition = 0;
let extracting = false;
let previewSequence = 0;
let fileSequence = 0;
let extractSequence = 0;
let previewTimer = null;
let previewUrl = null;

function updatePager() {
  if (activeTool === "extract") {
    previous.disabled = extractionPosition <= 0;
    next.disabled = !selectedPages.length || extractionPosition + 1 >= selectedPages.length;
    return;
  }
  previous.disabled = !totalPages || pageIndex === 0;
  next.disabled = !totalPages || pageIndex + 1 >= totalPages;
}

function formData(includePage = false) {
  const data = new FormData();
  data.append("file", sourceFile);
  data.append("position", document.querySelector('input[name="position"]:checked').value);
  data.append("format", document.querySelector('input[name="format"]:checked').value);
  data.append("start", document.querySelector("#start").value);
  data.append("skip", activeTool === "outline" ? String(totalPages) : document.querySelector("#skip").value);
  if (includePage) data.append("page", String(pageIndex));
  return data;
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
  const sequence = ++fileSequence;
  extractSequence += 1;
  clearTimeout(previewTimer);
  previewSequence += 1;
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  sourceFile = file;
  totalPages = 0;
  pageIndex = 0;
  selectedPages = [];
  extractionPosition = 0;
  extracting = false;
  pageSelection.value = "";
  pageSelection.disabled = true;
  pageSelection.removeAttribute("aria-invalid");
  selectionError.textContent = "";
  renderSelection();
  outline = [];
  fileLabel.textContent = file.name;
  fileSubtitle.textContent = (file.size / 1024 / 1024).toFixed(2) + " MiB";
  pageCount.textContent = "读取中";
  pageLabel.textContent = "—";
  download.disabled = true;
  renderOutline();
  setEmpty("正在读取 PDF", "请稍候");
  status.textContent = "正在读取页面信息…";
  try {
    const data = new FormData();
    data.append("file", file);
    const response = await fetch("/api/info", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "无法读取这个 PDF。");
    const result = await response.json();
    if (sequence !== fileSequence) return;
    totalPages = result.pages;
    if (!totalPages) throw new Error("该 PDF 没有页面。");
    pageSelection.disabled = false;
    pageCount.textContent = totalPages + " 页";
    pageLabel.textContent = "第 1 页，共 " + totalPages + " 页";
    download.disabled = false;
    status.textContent = "PDF 已就绪，正在生成预览…";
    renderPreview();
  } catch (error) {
    if (sequence !== fileSequence) return;
    pageCount.textContent = "无法读取";
    setEmpty("无法读取这个 PDF", "请检查文件是否完整且未加密");
    status.textContent = error.message;
    return;
  }
  try {
    const existing = await loadOutline(file);
    if (sequence !== fileSequence) return;
    outline = existing;
    renderOutline();
    if (activeTool === "outline") {
      status.textContent = outline.length
        ? "已读取 " + outline.length + " 个一级书签，可直接编辑。"
        : "PDF 已就绪，可添加章节书签。";
    }
  } catch (error) {
    if (sequence !== fileSequence) return;
    outlineList.textContent = error.message;
  }
}

async function renderPreview() {
  if (!sourceFile || !totalPages) return;
  clearTimeout(previewTimer);
  const sequence = ++previewSequence;
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  updatePager();
  if (activeTool === "extract" && !selectedPages.length) {
    pageLabel.textContent = "—";
    setEmpty("选择要提取的页面", "输入页码范围后即可预览");
    status.textContent = selectionError.textContent || "请输入要提取的页码。";
    return;
  }
  setEmpty("正在生成预览", "第 " + (pageIndex + 1) + " 页");
  const data = activeTool === "extract" ? new FormData() : formData(true);
  if (activeTool === "extract") {
    data.append("file", sourceFile);
    data.append("page", String(pageIndex));
    data.append("original", "1");
    status.textContent = `已选择 ${selectedPages.length} 页，顺序和重复页均会保留。`;
  }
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
    pageLabel.textContent = activeTool === "extract"
      ? `提取顺序第 ${extractionPosition + 1} 项（原第 ${pageIndex + 1} 页）`
      : "第 " + (pageIndex + 1) + " 页，共 " + totalPages + " 页";
    if (activeTool === "outline") {
      status.textContent = "已定位到第 " + (pageIndex + 1) + " 页，可将书签指向此页。";
    } else if (activeTool === "numbers") {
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

function parseSelection(spec) {
  if (!spec.trim()) return { pages: [], error: "请输入要提取的页码。" };
  const pages = [];
  for (const rawPart of spec.split(",")) {
    const part = rawPart.trim();
    if (!part) return { pages: [], error: "逗号之间或末尾不能留空。" };
    const match = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(part);
    if (!match) return { pages: [], error: `“${part}”格式无效，请使用 1 或 2-4。` };
    const first = Number(match[1]);
    const last = Number(match[2] || match[1]);
    if (first < 1 || last < 1) return { pages: [], error: "页码必须从 1 开始。" };
    if (first > last) return { pages: [], error: `页码范围“${part}”不能倒序。` };
    if (last > totalPages) return { pages: [], error: `页码 ${last} 超出 PDF 总页数 ${totalPages}。` };
    for (let page = first; page <= last; page += 1) pages.push(page - 1);
  }
  return { pages, error: "" };
}

function selectedPageSpec() {
  return selectedPages.map((page) => page + 1).join(",");
}

function updateExtractDownload() {
  extractDownload.disabled = extracting || !sourceFile || !totalPages || !selectedPages.length;
}

function renderSelection() {
  selectionCount.textContent = selectedPages.length
    ? `已选择 ${selectedPages.length} 页`
    : "尚未选择页面";
  updateExtractDownload();
  if (!selectedPages.length) {
    selectionList.innerHTML = '<li class="selection-empty">输入页码范围以生成页面列表。</li>';
    return;
  }
  const entries = document.createDocumentFragment();
  selectedPages.forEach((page, index) => {
    const entry = document.createElement("li");
    entry.className = "selection-entry";
    const preview = document.createElement("button");
    preview.className = "selection-preview";
    preview.type = "button";
    preview.dataset.action = "preview";
    preview.dataset.position = String(index);
    preview.setAttribute("aria-label", `预览提取顺序第 ${index + 1} 项，原 PDF 第 ${page + 1} 页`);
    const order = document.createElement("span");
    order.className = "selection-order";
    order.textContent = String(index + 1);
    const label = document.createElement("span");
    label.className = "selection-page";
    label.textContent = `原 PDF 第 ${page + 1} 页`;
    preview.append(order, label);
    const actions = document.createElement("div");
    actions.className = "selection-actions";
    for (const [action, icon, title, disabled] of [
      ["up", "↑", "上移", index === 0],
      ["down", "↓", "下移", index === selectedPages.length - 1],
      ["remove", "×", "移除", false],
    ]) {
      const button = document.createElement("button");
      button.className = "selection-control";
      button.type = "button";
      button.dataset.action = action;
      button.dataset.position = String(index);
      button.setAttribute("aria-label", `${title}第 ${index + 1} 项，原 PDF 第 ${page + 1} 页`);
      button.title = title;
      button.textContent = icon;
      button.disabled = disabled || extracting;
      actions.append(button);
    }
    entry.append(preview, actions);
    entries.append(entry);
  });
  selectionList.replaceChildren(entries);
}

function previewSelection(position) {
  selectionList.children[extractionPosition]?.classList.remove("current");
  extractionPosition = position;
  selectionList.children[position]?.classList.add("current");
  pageIndex = selectedPages[position] ?? 0;
  renderPreview();
}

function updateSelection() {
  const parsed = parseSelection(pageSelection.value);
  if (parsed.error === selectionError.textContent && parsed.pages.length === selectedPages.length &&
      parsed.pages.every((page, index) => page === selectedPages[index])) return;
  selectedPages = parsed.pages;
  selectionError.textContent = parsed.error;
  pageSelection.setAttribute("aria-invalid", String(Boolean(parsed.error)));
  renderSelection();
  selectionList.scrollTop = 0;
  previewSelection(0);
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
  if (tool === "extract") {
    extractionPosition = Math.min(extractionPosition, Math.max(0, selectedPages.length - 1));
    pageIndex = selectedPages[extractionPosition] ?? 0;
    previewTitle.textContent = "检查提取页面";
  } else {
    previewTitle.textContent = tool === "outline" ? "检查章节目标页" : "检查页码位置";
  }
  updatePager();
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

document.querySelectorAll('input[name="position"], input[name="format"]').forEach((input) => {
  input.addEventListener("change", schedulePreview);
});
document.querySelectorAll("#start, #skip").forEach((input) => {
  input.addEventListener("input", schedulePreview);
});
pageSelection.addEventListener("input", updateSelection);
pageSelection.addEventListener("change", updateSelection);
selectionList.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button || button.disabled || extracting) return;
  const position = Number(button.dataset.position);
  if (!Number.isInteger(position) || position < 0 || position >= selectedPages.length) return;
  const { action } = button.dataset;
  if (action === "preview") {
    previewSelection(position);
    return;
  }
  if (action === "up" || action === "down") {
    const target = position + (action === "up" ? -1 : 1);
    if (target < 0 || target >= selectedPages.length) return;
    [selectedPages[position], selectedPages[target]] = [selectedPages[target], selectedPages[position]];
    if (extractionPosition === position) extractionPosition = target;
    else if (extractionPosition === target) extractionPosition = position;
  } else if (action === "remove") {
    selectedPages.splice(position, 1);
    if (position < extractionPosition) extractionPosition -= 1;
    else if (position === extractionPosition) extractionPosition = Math.min(position, selectedPages.length - 1);
    if (extractionPosition < 0) extractionPosition = 0;
  } else {
    return;
  }
  pageSelection.value = selectedPageSpec();
  renderSelection();
  previewSelection(extractionPosition);
});
previous.addEventListener("click", () => {
  if (activeTool === "extract") {
    if (extractionPosition > 0) previewSelection(extractionPosition - 1);
    return;
  }
  if (pageIndex > 0) {
    pageIndex -= 1;
    updatePager();
    schedulePreview();
  }
});
next.addEventListener("click", () => {
  if (activeTool === "extract") {
    if (extractionPosition + 1 < selectedPages.length) previewSelection(extractionPosition + 1);
    return;
  }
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

extractDownload.addEventListener("click", async () => {
  if (!sourceFile || !totalPages || !selectedPages.length || extracting) return;
  const file = sourceFile;
  const fileToken = fileSequence;
  const requestToken = ++extractSequence;
  const pageSpec = selectedPageSpec();
  extracting = true;
  pageSelection.disabled = true;
  renderSelection();
  status.textContent = "正在提取页面并生成 PDF…";
  try {
    const data = new FormData();
    data.append("file", file);
    data.append("pages", pageSpec);
    const response = await fetch("/api/extract", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "PDF 页面提取失败。");
    const pdf = await response.blob();
    if (fileToken !== fileSequence || requestToken !== extractSequence) return;
    const pageCount = response.headers.get("X-Page-Count") || String(selectedPages.length);
    const url = URL.createObjectURL(pdf);
    const link = document.createElement("a");
    link.href = url;
    link.download = "已提取_" + file.name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = `已下载提取后的 PDF，共 ${pageCount} 页，原文件保持不变。`;
  } catch (error) {
    if (fileToken === fileSequence && requestToken === extractSequence) status.textContent = error.message;
  } finally {
    if (requestToken === extractSequence) {
      extracting = false;
      pageSelection.disabled = !sourceFile || !totalPages;
      renderSelection();
    }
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
