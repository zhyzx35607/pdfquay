const fileInput = document.querySelector("#file-input");
const uploadArea = document.querySelector("#upload-area");
const uploadPanel = document.querySelector("#upload-panel");
const previewPanel = document.querySelector("#preview-panel");
const fileLabel = document.querySelector("#file-label");
const fileSubtitle = document.querySelector("#file-subtitle");
const pageWrap = document.querySelector("#page-wrap");
const pageCount = document.querySelector("#page-count");
const pageLabel = document.querySelector("#page-label");
const previewTitle = document.querySelector("#preview-title");
const previewFoot = document.querySelector(".preview-foot");
const introEyebrow = document.querySelector("#intro-eyebrow");
const introTitle = document.querySelector("#intro-title");
const introDescription = document.querySelector("#intro-description");
const previous = document.querySelector("#prev");
const next = document.querySelector("#next");
const download = document.querySelector("#download");
const extractRanges = document.querySelector("#extract-ranges");
const extractSourceCount = document.querySelector("#extract-source-count");
const extractRangeError = document.querySelector("#extract-range-error");
const extractPageList = document.querySelector("#extract-page-list");
const downloadExtracted = document.querySelector("#download-extracted");
const splitModeInputs = [...document.querySelectorAll('input[name="split-mode"]')];
const pagesPerFile = document.querySelector("#pages-per-file");
const batchSizeError = document.querySelector("#batch-size-error");
const batchRangeList = document.querySelector("#batch-ranges");
const fixedSplitControls = document.querySelector("#fixed-split-controls");
const manualSplitControls = document.querySelector("#manual-split-controls");
const bookmarkSplitControls = document.querySelector("#bookmark-split-controls");
const bookmarkSplitStatus = document.querySelector("#bookmark-split-status");
const bookmarkSplitItemsList = document.querySelector("#bookmark-split-items");
const splitRangeList = document.querySelector("#split-ranges");
const addSplitRange = document.querySelector("#add-split-range");
const downloadSplit = document.querySelector("#download-batch-split");
const addOutlineRoot = document.querySelector("#add-outline-root");
const saveOutline = document.querySelector("#save-outline");
const outlineList = document.querySelector("#outline-list");
const organizerList = document.querySelector("#organizer-pages");
const organizerSequence = document.querySelector("#organizer-sequence");
const organizerCount = document.querySelector("#organizer-count");
const undoPageRemoval = document.querySelector("#undo-page-removal");
const downloadOrganized = document.querySelector("#download-organized");
const a4Status = document.querySelector("#a4-status");
const a4OrientationInputs = [...document.querySelectorAll('input[name="a4-orientation"]')];
const downloadA4 = document.querySelector("#download-a4");
const rotateRanges = document.querySelector("#rotate-ranges");
const rotateRangeError = document.querySelector("#rotate-range-error");
const rotateSummary = document.querySelector("#rotate-summary");
const rotateAngleInputs = [...document.querySelectorAll('input[name="rotate-angle"]')];
const downloadRotated = document.querySelector("#download-rotated");
const mergeSummary = document.querySelector("#merge-summary");
const mergeFilesList = document.querySelector("#merge-files");
const mergePagesList = document.querySelector("#merge-pages");
const resetMergePages = document.querySelector("#reset-merge-pages");
const downloadMerged = document.querySelector("#download-merged");
const mergeOrderModeInput = document.querySelector("#merge-order-mode");
const mergeHelp = document.querySelector("#merge-help");
const mergePageOrganizer = document.querySelector("#merge-page-organizer");
const duplexFrontInput = document.querySelector("#duplex-front-input");
const duplexBackInput = document.querySelector("#duplex-back-input");
const duplexFrontName = document.querySelector("#duplex-front-name");
const duplexBackName = document.querySelector("#duplex-back-name");
const duplexReverseBack = document.querySelector("#duplex-reverse-back");
const duplexSummary = document.querySelector("#duplex-summary");
const duplexError = document.querySelector("#duplex-error");
const duplexMapping = document.querySelector("#duplex-mapping");
const downloadDuplex = document.querySelector("#download-duplex");
const metadataInput = document.querySelector("#metadata-file-input");
const metadataFileName = document.querySelector("#metadata-file-name");
const metadataMessage = document.querySelector("#metadata-message");
const metadataCurrentList = document.querySelector("#metadata-current-list");
const metadataEditList = document.querySelector("#metadata-edit-list");
const downloadMetadata = document.querySelector("#download-metadata");
const status = document.querySelector("#status");

let sourceFile = null;
let totalPages = 0;
let pageIndex = 0;
let activeTool = "numbers";
let extractedPages = [];
let extractionValid = false;
let extractionError = "";
let extractionSequence = 0;
let extractionTimer = null;
let extractionDownloadInProgress = false;
let splitRanges = [""];
let splitDownloading = false;
let bookmarkSplitItems = [];
let bookmarkSplitPageCount = 0;
let bookmarkSplitStatusState = "idle";
let bookmarkSplitError = "";
let bookmarkSplitSelectedIds = new Set();
let bookmarkSplitSequence = 0;
let fileLoadSequence = 0;
let outline = [];
let organizerPages = [];
let removedOrganizerPages = [];
let organizerRotations = [];
let organizerPreviewCache = new Map();
let organizerPreviewObserver = null;
let draggedOrganizerPage = null;
let organizerPreviewGeneration = 0;
let previewSequence = 0;
let previewTimer = null;
let previewUrl = null;
let mergeFiles = [];
let mergePages = [];
let mergeOrderMode = "files";
let draggedMergeFile = null;
let mergeInfoSequence = 0;
let mergeInfoStatus = "idle";
let mergeInfoError = "";
let mergeTotalPages = 0;
let mergeDownloading = false;
let draggedMergePage = null;
let rotationDownloading = false;
let a4FileLoading = false;
let a4Downloading = false;
let a4DownloadResult = "";
let duplexFrontFile = null;
let duplexBackFile = null;
let duplexInfoSequence = 0;
let duplexInfo = null;
let duplexInfoStatus = "idle";
let duplexDownloading = false;
let metadataFile = null;
let metadataValues = null;
let metadataInfoSequence = 0;
let metadataLoading = false;
let metadataDownloading = false;

const metadataFieldDefinitions = [
  { key: "Title", label: "标题" },
  { key: "Author", label: "作者" },
  { key: "Subject", label: "主题" },
  { key: "Keywords", label: "关键词" },
  { key: "Creator", label: "创建程序" },
  { key: "Producer", label: "PDF 生成器" },
  { key: "CreationDate", label: "创建日期" },
  { key: "ModDate", label: "修改日期" },
  { key: "Trapped", label: "陷印状态", options: ["True", "False", "Unknown"] },
];

function renderMetadataCurrent() {
  metadataCurrentList.replaceChildren();
  metadataFieldDefinitions.forEach((field) => {
    const term = document.createElement("dt");
    term.textContent = field.label;
    const value = document.createElement("dd");
    value.textContent = metadataValues && Object.hasOwn(metadataValues, field.key)
      ? metadataValues[field.key]
      : metadataValues ? "未设置" : "—";
    metadataCurrentList.append(term, value);
  });
}

function renderMetadataEditFields() {
  metadataEditList.replaceChildren();
  metadataFieldDefinitions.forEach((field) => {
    const row = document.createElement("div");
    row.className = "metadata-edit-row";

    const toggle = document.createElement("label");
    toggle.className = "metadata-edit-toggle";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.dataset.metadataEnabled = field.key;
    checkbox.setAttribute("aria-label", `修改${field.label}`);
    const toggleText = document.createElement("span");
    toggleText.textContent = field.label;
    toggle.append(checkbox, toggleText);

    const valueLabel = document.createElement("label");
    valueLabel.className = "metadata-value-field";
    const valueText = document.createElement("span");
    valueText.textContent = "新值";
    let valueControl;
    if (field.options) {
      valueControl = document.createElement("select");
      field.options.forEach((optionValue) => {
        const option = document.createElement("option");
        option.value = optionValue;
        option.textContent = optionValue;
        valueControl.append(option);
      });
      const currentValue = metadataValues?.[field.key];
      valueControl.value = field.options.includes(currentValue) ? currentValue : "Unknown";
    } else {
      valueControl = document.createElement("input");
      valueControl.type = "text";
      valueControl.value = metadataValues?.[field.key] || "";
    }
    valueControl.dataset.metadataValue = field.key;
    valueControl.setAttribute("aria-label", `${field.label}新值`);
    valueLabel.append(valueText, valueControl);
    row.append(toggle, valueLabel);
    metadataEditList.append(row);
  });
  updateMetadataControls();
}

function updateMetadataControls() {
  const ready = Boolean(metadataFile && metadataValues && !metadataLoading && !metadataDownloading);
  metadataEditList.querySelectorAll("input, select").forEach((control) => {
    control.disabled = !ready;
  });
  const hasSelectedField = Boolean(metadataEditList.querySelector("input[data-metadata-enabled]:checked"));
  downloadMetadata.disabled = !ready || !hasSelectedField;
}

async function loadMetadataInfo(file, sequence) {
  const data = new FormData();
  data.append("file", file, file.name);
  try {
    const response = await fetch("/api/metadata/info", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "无法读取 PDF 元数据。");
    const body = await response.json();
    if (!body.metadata || typeof body.metadata !== "object" || Array.isArray(body.metadata)) {
      throw new Error("PDF 元数据响应无效，请重试。");
    }
    if (sequence !== metadataInfoSequence) return;
    metadataValues = body.metadata;
    metadataLoading = false;
    renderMetadataCurrent();
    renderMetadataEditFields();
    metadataMessage.textContent = "已读取 PDF 元数据；勾选字段后可设置新值。";
  } catch (error) {
    if (sequence !== metadataInfoSequence) return;
    metadataValues = null;
    metadataLoading = false;
    renderMetadataCurrent();
    renderMetadataEditFields();
    metadataMessage.textContent = error instanceof TypeError
      ? "读取 PDF 元数据失败，请检查网络后重试。"
      : error instanceof SyntaxError
        ? "PDF 元数据响应无效，请重试。"
        : error.message || "无法读取 PDF 元数据，请检查文件是否完整且未加密。";
  } finally {
    if (sequence === metadataInfoSequence) updateMetadataControls();
  }
}

function selectMetadataFile(file) {
  const sequence = ++metadataInfoSequence;
  metadataFile = null;
  metadataValues = null;
  metadataLoading = false;
  metadataFileName.textContent = file?.name || "尚未选择文件";
  renderMetadataCurrent();
  renderMetadataEditFields();
  if (!file) {
    metadataMessage.textContent = "请选择 PDF 文件以查看元数据。";
    return;
  }
  if (!(file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"))) {
    metadataFileName.textContent = "尚未选择文件";
    metadataMessage.textContent = "请选择 PDF 文件。";
    return;
  }
  if (file.size > 50 * 1024 * 1024) {
    metadataFileName.textContent = "尚未选择文件";
    metadataMessage.textContent = "PDF 文件不能超过 50 MiB。";
    return;
  }
  metadataFile = file;
  metadataLoading = true;
  metadataMessage.textContent = "正在读取 PDF 元数据…";
  updateMetadataControls();
  loadMetadataInfo(file, sequence);
}

renderMetadataCurrent();
renderMetadataEditFields();

function updatePager() {
  const pageCountForTool = pageCountForActiveTool();
  previous.disabled = !pageCountForTool || pageIndex === 0;
  next.disabled = !pageCountForTool || pageIndex + 1 >= pageCountForTool;
}

function pageCountForActiveTool() {
  if (activeTool === "merge") return mergeInfoStatus === "ready" ? mergeOutputPages().length : 0;
  if (activeTool === "duplex") return 0;
  if (activeTool === "metadata") return 0;
  if (activeTool === "organizer") return organizerPages.length;
  if (activeTool === "extract") return extractionValid ? extractedPages.length : 0;
  if (activeTool === "split") return splitPreviewPages().length;
  return totalPages;
}

function renderDuplexMapping(mapping = []) {
  duplexMapping.replaceChildren();
  if (!mapping.length) {
    const empty = document.createElement("li");
    empty.textContent = "选择两个 PDF 后显示完整的输出页序。";
    duplexMapping.append(empty);
    return;
  }
  mapping.forEach((item) => {
    const entry = document.createElement("li");
    const side = item.side === "front" ? "正面" : "背面";
    const sourceFile = typeof item.source_file === "string" && item.source_file.trim()
      ? item.source_file
      : `${side} PDF`;
    entry.textContent = `第 ${item.output_page} 页：${sourceFile} · 来源第 ${item.source_page} 页`;
    duplexMapping.append(entry);
  });
}

function updateDuplexControls() {
  const hasFiles = Boolean(duplexFrontFile && duplexBackFile);
  duplexFrontName.textContent = duplexFrontFile?.name || "尚未选择文件";
  duplexBackName.textContent = duplexBackFile?.name || "尚未选择文件";
  duplexFrontInput.disabled = duplexDownloading;
  duplexBackInput.disabled = duplexDownloading;
  duplexReverseBack.disabled = duplexDownloading;
  downloadDuplex.disabled = duplexDownloading || duplexInfoStatus !== "ready" || !duplexInfo;

  if (activeTool !== "duplex") return;
  if (duplexInfoStatus === "ready" && duplexInfo) {
    pageCount.textContent = `${duplexInfo.output_pages} 页`;
  } else if (duplexInfoStatus === "loading") {
    pageCount.textContent = "读取中";
  } else if (duplexInfoStatus === "error") {
    pageCount.textContent = "页数无效";
  } else {
    pageCount.textContent = hasFiles ? "等待读取" : "等待文件";
  }
}

async function refreshDuplexInfo() {
  const sequence = ++duplexInfoSequence;
  duplexInfo = null;
  duplexInfoStatus = "idle";
  duplexError.textContent = "";
  renderDuplexMapping();

  if (!duplexFrontFile || !duplexBackFile) {
    duplexSummary.textContent = "选择正面和背面 PDF 后显示页数与输出顺序。";
    updateDuplexControls();
    return;
  }

  const invalidFile = [duplexFrontFile, duplexBackFile].find((file) =>
    !(file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"))
  );
  if (invalidFile) {
    duplexInfoStatus = "error";
    duplexError.textContent = "请选择有效的 PDF 文件。";
    duplexSummary.textContent = "文件格式无效。";
    updateDuplexControls();
    return;
  }

  if (duplexFrontFile.size + duplexBackFile.size > 50 * 1024 * 1024) {
    duplexInfoStatus = "error";
    duplexError.textContent = "正反面 PDF 总大小超过 50 MiB 上传限制，请缩小文件后重试。";
    duplexSummary.textContent = "文件总大小超过 50 MiB。";
    updateDuplexControls();
    return;
  }

  duplexInfoStatus = "loading";
  duplexSummary.textContent = "正在读取正面与背面 PDF 页数…";
  updateDuplexControls();
  const data = new FormData();
  data.append("front", duplexFrontFile, duplexFrontFile.name);
  data.append("back", duplexBackFile, duplexBackFile.name);
  data.append("reverse_back", String(duplexReverseBack.checked));

  try {
    const response = await fetch("/api/duplex/info", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "无法读取双面扫描 PDF。");
    const result = await response.json();
    if (sequence !== duplexInfoSequence) return;
    if (result.valid === false) {
      duplexInfo = null;
      duplexInfoStatus = "error";
      duplexSummary.textContent = "请检查正反面 PDF 页数后重试。";
      duplexError.textContent = result.error || "无法生成输出顺序。";
      updateDuplexControls();
      return;
    }
    duplexInfo = result;
    duplexInfoStatus = "ready";
    duplexSummary.textContent = `正面 ${result.front_pages} 页 · 背面 ${result.back_pages} 页 · 输出 ${result.output_pages} 页`;
    renderDuplexMapping(result.mapping);
    updateDuplexControls();
  } catch (error) {
    if (sequence !== duplexInfoSequence) return;
    duplexInfo = null;
    duplexInfoStatus = "error";
    duplexSummary.textContent = "无法生成输出顺序。";
    duplexError.textContent = error.message;
    updateDuplexControls();
  }
}

function updateExtractionControls() {
  extractRanges.disabled = !sourceFile || !totalPages;
  downloadExtracted.disabled = !sourceFile || !extractionValid || extractionDownloadInProgress;
  extractSourceCount.textContent = !sourceFile
    ? "选择 PDF 后显示原文页数。"
    : !totalPages
      ? extractionError ? "无法读取原 PDF 页数。" : "正在读取原文页数…"
      : `原 PDF 共 ${totalPages} 页，可输入 1-${totalPages}。`;
  extractRangeError.textContent = sourceFile && totalPages ? extractionError : "";
  extractRanges.setAttribute("aria-invalid", String(Boolean(sourceFile && totalPages && extractionError)));
  if (activeTool === "extract") {
    pageCount.textContent = !sourceFile
      ? "等待文件"
      : !totalPages ? "读取中" : extractionValid
        ? `${extractedPages.length} 个输出页面`
        : extractionError ? "范围无效" : "解析范围中";
  }
}

function splitRangeError(range) {
  const spec = range.trim();
  if (!spec) return "请输入页码范围。";
  if (!totalPages) return "等待读取 PDF 页面总数。";

  for (const rawPiece of spec.split(",")) {
    const piece = rawPiece.trim();
    const match = piece.match(/^(\d+)(?:\s*-\s*(\d+))?$/);
    if (!match) return `“${piece}”格式无效，请使用 1 或 2-4。`;

    const first = Number(match[1]);
    const last = Number(match[2] || match[1]);
    if (first < 1 || last < 1) return "页码必须从 1 开始。";
    if (first > last) return `范围“${piece}”不能倒序。`;
    if (!Number.isSafeInteger(first) || !Number.isSafeInteger(last) || last > totalPages) {
      return `页码须在 1 到 ${totalPages} 之间。`;
    }
  }
  return "";
}

function rotationRangeSelection(range) {
  const error = splitRangeError(range);
  if (error) return { error, count: 0 };

  const selectedPages = new Set();
  for (const rawPiece of range.trim().split(",")) {
    const match = rawPiece.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
    const first = Number(match[1]);
    const last = Number(match[2] || match[1]);
    for (let page = first; page <= last; page += 1) {
      if (selectedPages.has(page)) return { error: `第 ${page} 页被重复指定。`, count: 0 };
      selectedPages.add(page);
    }
  }
  return { error: "", count: selectedPages.size };
}

function activeSplitMode() {
  return splitModeInputs.find((input) => input.checked)?.value || "fixed";
}

function pagesPerFileError() {
  const value = pagesPerFile.value.trim();
  if (!sourceFile || !totalPages) return "";
  if (!value) return "请输入每卷页数。";
  if (!/^\d+$/.test(value)) return "每卷页数必须是大于 0 的整数。";

  const count = Number(value);
  if (!Number.isSafeInteger(count)) return "每卷页数超出有效范围。";
  if (count < 1) return "每卷页数必须大于 0。";
  return "";
}

function batchSplitRanges() {
  const error = pagesPerFileError();
  if (error || !totalPages) return [];

  const count = Number(pagesPerFile.value.trim());
  return Array.from({ length: Math.ceil(totalPages / count) }, (_, index) => {
    const first = index * count + 1;
    const last = Math.min(first + count - 1, totalPages);
    return first === last ? String(first) : `${first}-${last}`;
  });
}

function splitRangesForActiveMode() {
  return activeSplitMode() === "fixed" ? batchSplitRanges() : splitRanges;
}

function selectedBookmarkSplitItems() {
  return bookmarkSplitItems.filter((item) => bookmarkSplitSelectedIds.has(item.id));
}

function splitPreviewPages() {
  if (activeSplitMode() === "bookmark") {
    return selectedBookmarkSplitItems().flatMap((item, rangeIndex) => {
      const first = Number(item.start_page);
      const last = Number(item.end_page);
      if (!Number.isSafeInteger(first) || !Number.isSafeInteger(last) || first < 1 || first > last) return [];
      return Array.from({ length: last - first + 1 }, (_, offset) => ({
        pdf: rangeIndex + 1,
        page: offset + 1,
        sourcePage: first + offset,
      }));
    });
  }
  const ranges = splitRangesForActiveMode();
  if (!sourceFile || !totalPages || !ranges.length || ranges.some(splitRangeError)) return [];
  return ranges.flatMap((range, rangeIndex) => {
    let pagePosition = 0;
    return range.trim().split(",").flatMap((rawPiece) => {
      const match = rawPiece.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
      const first = Number(match[1]);
      const last = Number(match[2] || match[1]);
      return Array.from({ length: last - first + 1 }, (_, offset) => ({
        pdf: rangeIndex + 1,
        page: ++pagePosition,
        sourcePage: first + offset,
      }));
    });
  });
}

function updateSplitControls() {
  const mode = activeSplitMode();
  const hasPages = Boolean(sourceFile && totalPages);
  const fixedMode = mode === "fixed";
  const manualMode = mode === "manual";
  const bookmarkMode = mode === "bookmark";
  fixedSplitControls.hidden = !fixedMode;
  manualSplitControls.hidden = !manualMode;
  bookmarkSplitControls.hidden = !bookmarkMode;
  splitModeInputs.forEach((input) => {
    input.disabled = splitDownloading;
  });
  pagesPerFile.disabled = !hasPages || !fixedMode || splitDownloading;
  addSplitRange.disabled = !hasPages || !manualMode || splitDownloading;
  renderBookmarkSplitItems();

  const batchError = pagesPerFileError();
  batchSizeError.textContent = hasPages && fixedMode ? batchError : "";
  pagesPerFile.setAttribute("aria-invalid", String(Boolean(hasPages && fixedMode && batchError)));
  renderBatchRanges();

  const errors = splitRanges.map(splitRangeError);
  const pages = splitPreviewPages();
  splitRangeList.querySelectorAll(".split-range-row").forEach((row, index) => {
    const input = row.querySelector("input");
    const error = row.querySelector(".split-range-error");
    const remove = row.querySelector("button");
    const message = !sourceFile
      ? "选择 PDF 后输入页码范围。"
      : errors[index] || "页码范围有效。";
    input.disabled = !hasPages || !manualMode || splitDownloading;
    remove.disabled = !hasPages || !manualMode || splitDownloading;
    input.setAttribute("aria-describedby", error.id);
    input.setAttribute("aria-invalid", String(Boolean(hasPages && manualMode && errors[index])));
    error.textContent = message;
    error.classList.toggle("is-valid", Boolean(hasPages && manualMode && !errors[index]));
    error.classList.toggle("is-muted", !hasPages || !manualMode);
  });
  const activeRanges = bookmarkMode ? [] : splitRangesForActiveMode();
  const activeErrors = activeRanges.map(splitRangeError);
  const selectedBookmarks = selectedBookmarkSplitItems();
  downloadSplit.disabled = splitDownloading || !hasPages || (bookmarkMode
    ? bookmarkSplitStatusState !== "ready" || !selectedBookmarks.length
    : !activeRanges.length || activeErrors.some(Boolean) || (fixedMode && Boolean(batchError)));
  if (activeTool === "split") {
    pageIndex = pages.length ? Math.min(pageIndex, pages.length - 1) : 0;
    pageCount.textContent = !sourceFile
      ? "等待文件"
      : !totalPages ? "读取中" : bookmarkMode
        ? bookmarkSplitStatusState === "loading" ? "正在读取章节书签"
          : bookmarkSplitStatusState === "error" ? "书签读取失败"
            : bookmarkSplitStatusState !== "ready" ? "等待章节书签"
              : !bookmarkSplitItems.length ? "没有章节书签"
                : !selectedBookmarks.length ? "请选择章节书签"
                  : `${pages.length} 个拆分页面 · ${selectedBookmarks.length} 个章节`
        : fixedMode && batchError
          ? "每卷页数无效" : activeErrors.some(Boolean) || !activeRanges.length
            ? "范围无效" : `${pages.length} 个拆分页面 · ${activeRanges.length} 个 PDF`;
    updatePager();
  }
}

function renderBookmarkSplitItems() {
  bookmarkSplitItemsList.replaceChildren();
  const disabled = !sourceFile || !totalPages || bookmarkSplitStatusState !== "ready" || splitDownloading;
  bookmarkSplitStatus.classList.toggle("is-error", bookmarkSplitStatusState === "error");
  if (!sourceFile || !totalPages) {
    bookmarkSplitStatus.textContent = "选择 PDF 后读取章节书签。";
    return;
  }
  if (bookmarkSplitStatusState === "idle" || bookmarkSplitStatusState === "loading") {
    bookmarkSplitStatus.textContent = "正在读取章节书签…";
    return;
  }
  if (bookmarkSplitStatusState === "error") {
    bookmarkSplitStatus.textContent = bookmarkSplitError.includes("没有一级书签")
      ? "PDF 中没有一级书签，请切换到“手动输入范围”按页码拆分。"
      : bookmarkSplitError || "无法读取章节书签，请重试。";
    return;
  }
  if (!bookmarkSplitItems.length) {
    bookmarkSplitStatus.textContent = "没有可用于拆分的一级书签，请切换到“手动输入范围”按页码拆分。";
    const message = document.createElement("p");
    message.className = "bookmark-split-empty";
    message.textContent = "也可以先为 PDF 添加一级章节书签，再重新选择文件。";
    bookmarkSplitItemsList.append(message);
    return;
  }
  bookmarkSplitStatus.textContent = `共 ${bookmarkSplitItems.length} 个可拆分章节（一级书签）；已选择 ${selectedBookmarkSplitItems().length} 个。`;
  bookmarkSplitItems.forEach((item) => {
    const label = document.createElement("label");
    label.className = "bookmark-split-item";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = bookmarkSplitSelectedIds.has(item.id);
    checkbox.disabled = disabled;
    checkbox.dataset.bookmarkItemId = item.id;
    const copy = document.createElement("span");
    copy.className = "bookmark-split-item-copy";
    const title = document.createElement("strong");
    title.textContent = item.title || "未命名章节";
    const range = document.createElement("small");
    range.textContent = item.start_page === item.end_page
      ? `第 ${item.start_page} 页 · 1 页`
      : `第 ${item.start_page}–${item.end_page} 页 · ${item.page_count || item.end_page - item.start_page + 1} 页`;
    copy.append(title, range);
    label.append(checkbox, copy);
    bookmarkSplitItemsList.append(label);
  });
}

async function refreshBookmarkSplitPreview() {
  const file = sourceFile;
  if (!file || !totalPages || bookmarkSplitStatusState === "loading" || bookmarkSplitStatusState === "ready") return;
  const requestSequence = ++bookmarkSplitSequence;
  const fileSequence = fileLoadSequence;
  bookmarkSplitStatusState = "loading";
  bookmarkSplitError = "";
  bookmarkSplitItems = [];
  bookmarkSplitSelectedIds = new Set();
  updateSplitControls();
  const data = new FormData();
  data.append("file", file);
  try {
    const response = await fetch("/api/split/bookmarks/preview", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "无法读取章节书签。");
    const result = await response.json();
    if (requestSequence !== bookmarkSplitSequence || fileSequence !== fileLoadSequence || file !== sourceFile) return;
    const responsePageCount = Number(result.page_count);
    if (!Number.isSafeInteger(responsePageCount) || responsePageCount !== totalPages || !Array.isArray(result.items)) {
      throw new Error("章节书签预览数据无效，请重新选择 PDF 后重试。");
    }
    bookmarkSplitPageCount = responsePageCount;
    const items = result.items.map((item) => {
      const id = typeof item.id === "string" ? item.id.trim() : "";
      const startPage = Number(item.start_page);
      const endPage = Number(item.end_page);
      const itemPageCount = Number(item.page_count);
      if (!id || !Number.isSafeInteger(startPage) || !Number.isSafeInteger(endPage)
        || !Number.isSafeInteger(itemPageCount) || startPage < 1 || endPage < startPage
        || endPage > responsePageCount || itemPageCount !== endPage - startPage + 1) {
        throw new Error("章节书签页码无效，请重新选择 PDF 后重试。");
      }
      return {
        id,
        title: String(item.title || ""),
        start_page: startPage,
        end_page: endPage,
        page_count: itemPageCount,
      };
    });
    if (new Set(items.map((item) => item.id)).size !== items.length) {
      throw new Error("章节书签标识重复，请重新选择 PDF 后重试。");
    }
    bookmarkSplitItems = items;
    bookmarkSplitSelectedIds = new Set(bookmarkSplitItems.map((item) => item.id));
    bookmarkSplitStatusState = "ready";
  } catch (error) {
    if (requestSequence !== bookmarkSplitSequence || fileSequence !== fileLoadSequence || file !== sourceFile) return;
    bookmarkSplitStatusState = "error";
    bookmarkSplitError = error.message || "无法读取章节书签。";
  }
  if (requestSequence !== bookmarkSplitSequence || fileSequence !== fileLoadSequence || file !== sourceFile) return;
  updateSplitControls();
  if (activeTool === "split" && activeSplitMode() === "bookmark") renderPreview();
}

function renderBatchRanges() {
  batchRangeList.replaceChildren();
  const ranges = batchSplitRanges();
  if (!sourceFile || !totalPages) {
    const message = document.createElement("p");
    message.textContent = "选择 PDF 后显示分卷范围。";
    batchRangeList.append(message);
    return;
  }
  if (!ranges.length) {
    const message = document.createElement("p");
    message.textContent = "填写有效的每卷页数后显示分卷范围。";
    batchRangeList.append(message);
    return;
  }

  ranges.forEach((range, index) => {
    const item = document.createElement("p");
    item.textContent = `第 ${index + 1} 卷：${range}`;
    batchRangeList.append(item);
  });
}

function updateRotationControls() {
  const hasPages = Boolean(sourceFile && totalPages);
  const selection = rotationRangeSelection(rotateRanges.value);
  const error = hasPages ? selection.error : "";
  const angle = document.querySelector('input[name="rotate-angle"]:checked').value;
  rotateRanges.disabled = !hasPages;
  rotateRangeError.textContent = hasPages ? error : "";
  rotateRanges.setAttribute("aria-invalid", String(Boolean(hasPages && error)));
  downloadRotated.disabled = !hasPages || Boolean(error) || rotationDownloading;
  rotateSummary.textContent = hasPages && !error
    ? `将顺时针旋转 ${selection.count} 页，角度为 ${angle}°。`
    : hasPages
      ? `输入有效页码范围后，将显示旋转页数（顺时针 ${angle}°）。`
      : "选择 PDF 并输入有效页码范围后，将显示旋转页数和角度。";
  if (activeTool === "rotate") {
    pageCount.textContent = !sourceFile
      ? "等待文件"
      : !totalPages ? "读取中" : error ? "范围无效" : `${totalPages} 页`;
  }
}

function updateA4Controls() {
  const hasPages = Boolean(sourceFile && totalPages);
  downloadA4.disabled = !hasPages || a4FileLoading || a4Downloading;
  a4OrientationInputs.forEach((input) => {
    input.disabled = a4Downloading;
  });
  const orientation = a4OrientationInputs.find((input) => input.checked)?.value;
  const orientationLabel = orientation === "landscape" ? "横向" : "纵向";
  a4Status.textContent = a4Downloading
    ? "正在生成 A4 打印副本…"
    : !sourceFile
      ? "选择 PDF 后即可生成 A4 打印副本。"
      : a4FileLoading
        ? "正在读取 PDF 页面信息…"
        : !hasPages
          ? "无法读取 PDF，请检查文件是否完整且未加密。"
          : a4DownloadResult || `${totalPages} 页已就绪，将按 A4 ${orientationLabel}纸张生成打印副本。`;
}

function renderSplitRanges() {
  splitRangeList.replaceChildren();
  splitRanges.forEach((range, index) => {
    const row = document.createElement("div");
    row.className = "split-range-row";

    const label = document.createElement("label");
    label.className = "split-range-field";
    const title = document.createElement("span");
    title.textContent = `拆分范围 ${index + 1}`;
    const input = document.createElement("input");
    input.type = "text";
    input.inputMode = "text";
    input.autocomplete = "off";
    input.placeholder = "例如 1-3,5";
    input.value = range;
    input.disabled = !sourceFile || !totalPages;
    input.dataset.splitIndex = String(index);
    label.append(title, input);

    const remove = document.createElement("button");
    remove.className = "split-remove";
    remove.type = "button";
    remove.textContent = "移除";
    remove.setAttribute("aria-label", `移除拆分范围 ${index + 1}`);
    remove.disabled = !sourceFile || !totalPages;
    remove.dataset.splitRemove = String(index);

    const error = document.createElement("small");
    error.className = "split-range-error";
    error.id = `split-range-error-${index}`;
    row.append(label, remove, error);
    splitRangeList.append(row);
  });
  updateSplitControls();
}

function organizerFormData(page, order = organizerPages.map((item) => item.page)) {
  const data = new FormData();
  data.append("file", sourceFile);
  data.append("order", JSON.stringify(order));
  data.append("rotations", JSON.stringify(organizerRotations));
  data.append("page", String(page));
  return data;
}

function extractionFormData(includePage = false, file = sourceFile, ranges = extractRanges.value.trim(), page = pageIndex + 1) {
  const data = new FormData();
  data.append("file", file);
  data.append("ranges", ranges);
  if (includePage) data.append("page", String(page));
  return data;
}

function splitFormData(file, ranges) {
  const data = new FormData();
  data.append("file", file);
  ranges.forEach((range) => data.append("ranges", range.trim()));
  return data;
}

function batchSplitFormData(file, count) {
  const data = new FormData();
  data.append("file", file);
  data.append("pages_per_file", String(count));
  return data;
}

function bookmarkSplitFormData(file, itemIds) {
  const data = new FormData();
  data.append("file", file);
  itemIds.forEach((itemId) => data.append("item_ids", itemId));
  return data;
}

function startDownload(pdf, filename) {
  const url = URL.createObjectURL(pdf);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function mergeFormData(files = mergeFiles, pages = null, page = null) {
  const data = new FormData();
  files.forEach(({ file }) => data.append("files", file, file.name));
  if (pages) {
    data.append("order", JSON.stringify(pages.map((item) => ({
      file_index: files.indexOf(item.source),
      page: item.page,
    }))));
  }
  if (page !== null) data.append("page", String(page));
  return data;
}

function formatFileSize(bytes) {
  return `${(bytes / 1024 / 1024).toFixed(2)} MiB`;
}

function updateUploadLabel() {
  if (activeTool === "merge") {
    if (mergeFiles.length) {
      const totalBytes = mergeFiles.reduce((total, item) => total + item.file.size, 0);
      fileLabel.textContent = `${mergeFiles.length} 个 PDF 文件`;
      fileSubtitle.textContent = `${formatFileSize(totalBytes)} · 可继续添加文件`;
    } else {
      fileLabel.textContent = "点击选择 PDF 文件";
      fileSubtitle.textContent = "可多选文件，列表顺序就是合并顺序";
    }
    return;
  }
  fileLabel.textContent = sourceFile?.name || "点击选择 PDF 文件";
  fileSubtitle.textContent = sourceFile
    ? formatFileSize(sourceFile.size)
    : "或将文件拖放到这里";
}

function updateMergeControls() {
  const outputPages = mergeOutputPages();
  const totalBytes = mergeFiles.reduce((total, item) => total + item.file.size, 0);
  const exceedsLimit = totalBytes > 50 * 1024 * 1024;
  const sizeLabel = formatFileSize(totalBytes);
  if (!mergeFiles.length) {
    mergeSummary.textContent = "选择至少两个 PDF 文件。";
  } else if (exceedsLimit) {
    mergeSummary.textContent = `总大小为 ${sizeLabel}，超过 50 MiB 限制。请移除文件后再合并。`;
  } else if (mergeFiles.length < 2) {
    mergeSummary.textContent = `已选择 1 个 PDF（${sizeLabel}），还需至少 1 个文件。`;
  } else if (mergeInfoStatus === "loading") {
    mergeSummary.textContent = `正在读取 ${mergeFiles.length} 个 PDF 的页面数…`;
  } else if (mergeInfoStatus === "error") {
    mergeSummary.textContent = mergeInfoError;
  } else if (mergeInfoStatus === "ready") {
    mergeSummary.textContent = `${mergeFiles.length} 个 PDF · 源页面 ${mergeTotalPages} 页，输出 ${outputPages.length} 页 · ${sizeLabel}`;
  } else {
    mergeSummary.textContent = `${mergeFiles.length} 个 PDF · ${sizeLabel}`;
  }

  downloadMerged.disabled = mergeDownloading
    || mergeFiles.length < 2
    || !outputPages.length
    || exceedsLimit
    || mergeInfoStatus !== "ready";
  resetMergePages.disabled = mergeDownloading || mergeOrderMode !== "pages" || mergeInfoStatus !== "ready" || isDefaultMergePages();
  mergeOrderModeInput.disabled = mergeDownloading;
  fileInput.disabled = mergeDownloading;
  if (activeTool === "merge") {
    pageCount.textContent = mergeInfoStatus === "ready"
      ? `${outputPages.length} 页`
      : mergeFiles.length ? "读取中" : "等待文件";
    updatePager();
    updateUploadLabel();
  }
}

function renderMergeFiles() {
  mergeFilesList.replaceChildren();
  if (!mergeFiles.length) {
    const empty = document.createElement("li");
    empty.className = "merge-empty";
    empty.textContent = "选择至少两个 PDF 文件。";
    mergeFilesList.append(empty);
    renderMergePages();
    return;
  }

  mergeFiles.forEach(({ file, pageCount: count }, index) => {
    const row = document.createElement("li");
    row.className = "merge-file-row";
    row.draggable = !mergeDownloading;
    row.dataset.mergeFileIndex = String(index);

    const position = document.createElement("span");
    position.className = "merge-position";
    position.textContent = String(index + 1);
    position.setAttribute("aria-hidden", "true");

    const copy = document.createElement("div");
    copy.className = "merge-file-copy";
    const name = document.createElement("strong");
    name.textContent = file.name;
    name.title = file.name;
    const details = document.createElement("small");
    details.textContent = `${formatFileSize(file.size)} · ${count === null ? "页面数待读取" : `${count} 页`}`;
    copy.append(name, details);

    const controls = document.createElement("div");
    controls.className = "merge-controls";
    [
      ["up", "上移文件", "↑", index === 0],
      ["down", "下移文件", "↓", index === mergeFiles.length - 1],
      ["remove", "移除文件", "×", false],
    ].forEach(([action, label, icon, atBoundary]) => {
      const button = document.createElement("button");
      button.className = `merge-control${action === "remove" ? " remove-merge-file" : ""}`;
      button.type = "button";
      button.textContent = icon;
      button.title = label;
      button.setAttribute("aria-label", `${label} ${file.name}`);
      button.dataset.mergeAction = action;
      button.dataset.mergeIndex = String(index);
      button.disabled = mergeDownloading || Boolean(atBoundary);
      controls.append(button);
    });
    row.append(position, copy, controls);
    mergeFilesList.append(row);
  });
  renderMergePages();
}

function defaultMergePages() {
  return mergeFiles.flatMap((source) => Array.from(
    { length: source.pageCount || 0 },
    (_, index) => ({ source, page: index + 1 }),
  ));
}

function mergeOutputPages() {
  return mergeOrderMode === "pages" ? mergePages : defaultMergePages();
}

function sameMergePage(left, right) {
  return Boolean(left && right && left.source === right.source && left.page === right.page);
}

function setMergePages(pages, selected = mergePages[pageIndex], fallbackIndex = pageIndex) {
  mergePages = pages;
  const selectedIndex = selected ? mergePages.findIndex((item) => sameMergePage(item, selected)) : -1;
  pageIndex = selectedIndex >= 0
    ? selectedIndex
    : Math.min(fallbackIndex, Math.max(mergePages.length - 1, 0));
}

function regroupMergePages() {
  return mergeFiles.flatMap((source) => mergePages.filter((item) => item.source === source));
}

function moveMergeFile(from, to) {
  if (from < 0 || from >= mergeFiles.length || to < 0 || to >= mergeFiles.length || from === to) return;
  const selected = mergePages[pageIndex];
  const preservePageOrder = !isDefaultMergePages();
  const reordered = [...mergeFiles];
  const [item] = reordered.splice(from, 1);
  reordered.splice(to, 0, item);
  mergeFiles = reordered;
  if (!preservePageOrder) setMergePages(defaultMergePages(), selected);
  renderMergeFiles();
  if (activeTool === "merge") renderPreview();
}

function moveMergePage(from, to) {
  if (from < 0 || from >= mergePages.length || to < 0 || to >= mergePages.length || from === to) return;
  const selected = mergePages[pageIndex];
  const reordered = [...mergePages];
  const [item] = reordered.splice(from, 1);
  reordered.splice(to, 0, item);
  setMergePages(reordered, selected);
  renderMergeFiles();
  if (activeTool === "merge") renderPreview();
}

function isDefaultMergePages() {
  const defaults = defaultMergePages();
  return defaults.length === mergePages.length
    && defaults.every((item, index) => item.source === mergePages[index].source && item.page === mergePages[index].page);
}

function renderMergePages() {
  mergePagesList.replaceChildren();
  if (mergeInfoStatus !== "ready" || !mergePages.length) {
    const empty = document.createElement("li");
    empty.className = "merge-empty";
    empty.textContent = mergeInfoStatus === "loading"
      ? "正在读取页面信息…"
      : mergeInfoStatus === "error"
        ? "无法生成页面列表，请检查所选文件。"
        : "读取至少两个 PDF 后，将在此显示每一页。";
    mergePagesList.append(empty);
    updateMergeControls();
    return;
  }

  mergePages.forEach((item, index) => {
    const row = document.createElement("li");
    row.className = `merge-page-row${pageIndex === index ? " selected" : ""}`;
    row.draggable = !mergeDownloading;
    row.dataset.mergePageIndex = String(index);

    const select = document.createElement("button");
    select.className = "merge-page-select";
    select.type = "button";
    select.dataset.mergePageAction = "select";
    select.dataset.mergePageIndex = String(index);
    select.setAttribute("aria-label", `预览输出第 ${index + 1} 页：${item.source.file.name} 原第 ${item.page} 页`);
    select.setAttribute("aria-pressed", String(pageIndex === index));

    const position = document.createElement("span");
    position.className = "merge-page-position";
    position.textContent = String(index + 1);
    position.setAttribute("aria-hidden", "true");

    const copy = document.createElement("span");
    copy.className = "merge-page-copy";
    const title = document.createElement("strong");
    title.textContent = `输出第 ${index + 1} 页 · 原第 ${item.page} 页`;
    const source = document.createElement("small");
    source.textContent = item.source.file.name;
    source.title = item.source.file.name;
    copy.append(title, source);
    select.append(position, copy);

    const controls = document.createElement("div");
    controls.className = "merge-page-controls";
    [
      ["up", "上移", "↑", index === 0],
      ["down", "下移", "↓", index === mergePages.length - 1],
    ].forEach(([action, label, icon, atBoundary]) => {
      const button = document.createElement("button");
      button.className = "merge-page-control";
      button.type = "button";
      button.textContent = icon;
      button.title = label;
      button.setAttribute("aria-label", `${label}输出第 ${index + 1} 页，${item.source.file.name}原第 ${item.page} 页`);
      button.dataset.mergePageAction = action;
      button.dataset.mergePageIndex = String(index);
      button.disabled = mergeDownloading || Boolean(atBoundary);
      controls.append(button);
    });
    row.append(select, controls);
    mergePagesList.append(row);
  });
  pageIndex = Math.min(pageIndex, mergePages.length - 1);
  updateMergeControls();
}

async function refreshMergeInfo() {
  const sequence = ++mergeInfoSequence;
  const files = [...mergeFiles];
  const selected = mergePages[pageIndex];
  mergeTotalPages = 0;
  mergeInfoError = "";
  const totalBytes = files.reduce((total, item) => total + item.file.size, 0);
  if (files.length < 2 || totalBytes > 50 * 1024 * 1024) {
    mergeInfoStatus = "idle";
    files.forEach((item) => { item.pageCount = null; });
    mergePages = [];
    pageIndex = 0;
    renderMergeFiles();
    return;
  }

  mergeInfoStatus = "loading";
  files.forEach((item) => { item.pageCount = null; });
  renderMergeFiles();
  try {
    const response = await fetch("/api/merge/info", { method: "POST", body: mergeFormData(files) });
    if (!response.ok) return await readError(response, "无法读取待合并的 PDF。");
    const result = await response.json();
    if (sequence !== mergeInfoSequence) return;
    files.forEach((item, index) => {
      item.pageCount = Number(result.files?.[index]?.page_count) || 0;
    });
    mergeTotalPages = Number(result.total_pages) || 0;
    const seenPages = new Map(mergeFiles.map((source) => [source, new Set()]));
    const reconciledPages = mergePages.filter((item) => {
      const seen = seenPages.get(item.source);
      if (!seen || !Number.isInteger(item.page) || item.page < 1 || item.page > item.source.pageCount || seen.has(item.page)) {
        return false;
      }
      seen.add(item.page);
      return true;
    });
    defaultMergePages().forEach((item) => {
      const seen = seenPages.get(item.source);
      if (seen && !seen.has(item.page)) {
        seen.add(item.page);
        reconciledPages.push(item);
      }
    });
    setMergePages(reconciledPages, selected);
    mergeInfoStatus = "ready";
    renderMergeFiles();
    if (activeTool === "merge") renderPreview();
  } catch (error) {
    if (sequence !== mergeInfoSequence) return;
    mergeInfoStatus = "error";
    mergeInfoError = error.message;
    mergePages = [];
    pageIndex = 0;
    renderMergeFiles();
    if (activeTool === "merge") renderPreview();
    status.textContent = error.message;
  }
}

function addMergeFiles(files) {
  const selectedFiles = Array.from(files);
  if (!selectedFiles.length) return;
  const acceptedFiles = [];
  const rejectedFiles = [];
  selectedFiles.forEach((file) => {
    if (!(file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"))) {
      rejectedFiles.push(`${file.name} 不是 PDF 文件`);
    } else if (file.size > 50 * 1024 * 1024) {
      rejectedFiles.push(`${file.name} 超过 50 MiB 上传限制`);
    } else {
      acceptedFiles.push({ file, pageCount: null });
    }
  });
  if (acceptedFiles.length) mergeFiles.push(...acceptedFiles);
  renderMergeFiles();
  updateUploadLabel();
  if (acceptedFiles.length) {
    status.textContent = rejectedFiles.length
      ? `已添加 ${acceptedFiles.length} 个文件；未添加：${rejectedFiles.join("；")}`
      : "正在读取待合并 PDF 的页面信息…";
    refreshMergeInfo();
  } else if (rejectedFiles.length) {
    status.textContent = rejectedFiles.join("；");
  }
}

function showMergePreview() {
  renderPreview();
}

async function renderMergePreview() {
  const outputPages = mergeOutputPages();
  if (mergeInfoStatus !== "ready" || !outputPages.length) {
    ++previewSequence;
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
    setEmpty(
      mergeInfoStatus === "loading" ? "正在读取页面信息" : "没有可预览的页面",
      mergeInfoStatus === "error" ? mergeInfoError : "读取至少两个 PDF 后，将在此显示合并预览。",
    );
    pageLabel.textContent = "—";
    updatePager();
    return;
  }

  pageIndex = Math.min(pageIndex, outputPages.length - 1);
  updatePager();
  const sequence = ++previewSequence;
  const orderMode = mergeOrderMode;
  const files = [...mergeFiles];
  const pages = [...outputPages];
  const selected = pages[pageIndex];
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  setEmpty("正在生成合并预览", `输出第 ${pageIndex + 1} 页 · ${selected.source.file.name} 原第 ${selected.page} 页`);
  try {
    const response = await fetch("/api/merge/preview", {
      method: "POST",
      body: mergeFormData(files, orderMode === "pages" ? pages : null, pageIndex + 1),
    });
    if (!response.ok) return await readError(response, "合并页面预览生成失败。");
    const image = await response.blob();
    const currentFiles = files.length === mergeFiles.length
      && files.every((item, index) => item === mergeFiles[index]);
    const currentPages = pages.length === mergeOutputPages().length
      && pages.every((item, index) => sameMergePage(item, mergeOutputPages()[index]));
    if (sequence !== previewSequence || activeTool !== "merge" || mergeOrderMode !== orderMode || !currentFiles || !currentPages) return;
    previewUrl = URL.createObjectURL(image);
    const previewImage = document.createElement("img");
    previewImage.className = "preview-image";
    previewImage.alt = `输出第 ${pageIndex + 1} 页，${selected.source.file.name} 原第 ${selected.page} 页预览`;
    previewImage.src = previewUrl;
    pageWrap.replaceChildren(previewImage);
    pageLabel.textContent = `输出第 ${pageIndex + 1} 页（${selected.source.file.name} 原第 ${selected.page} 页），共 ${pages.length} 页`;
    status.textContent = `正在预览 ${selected.source.file.name} 原第 ${selected.page} 页，输出顺序已确认。`;
  } catch (error) {
    if (sequence !== previewSequence || activeTool !== "merge") return;
    setEmpty("预览暂不可用", error.message);
    status.textContent = error.message;
  }
}

function revokeOrganizerPreviews() {
  for (const url of organizerPreviewCache.values()) URL.revokeObjectURL(url);
  organizerPreviewCache.clear();
}

function organizerPreviewKey(item) {
  return `${item.page}:${organizerRotations[item.page - 1] || 0}`;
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
  return response.text().then((text) => {
    let body;
    try {
      body = JSON.parse(text);
    } catch {
      throw new Error(fallback);
    }
    throw new Error(body?.error || fallback);
  }, () => {
    throw new Error(fallback);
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

function renderOrganizer() {
  organizerCount.textContent = organizerPages.length
    ? `${organizerPages.length} 页，按当前顺序导出`
    : "没有可导出的页面";
  if (totalPages && activeTool === "organizer") {
    pageCount.textContent = `${organizerPages.length} / ${totalPages} 页`;
  }
  undoPageRemoval.disabled = !removedOrganizerPages.length;
  downloadOrganized.disabled = !sourceFile || !organizerPages.length;

  if (organizerPreviewObserver) organizerPreviewObserver.disconnect();
  organizerPreviewObserver = "IntersectionObserver" in window
    ? new IntersectionObserver((entries, observer) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        const image = entry.target.querySelector("img[data-preview-page]");
        if (image) loadOrganizerThumbnail(image);
        observer.unobserve(entry.target);
      }
    }, { root: organizerList, rootMargin: "120px" })
    : null;

  if (!organizerPages.length) {
    organizerList.innerHTML = '<li class="organizer-empty">所有页面均已移除。可撤回移除，或重新选择文件。</li>';
    organizerSequence.innerHTML = "<li>没有页面</li>";
    return;
  }

  organizerList.innerHTML = organizerPages.map((item, index) => {
    const rotation = organizerRotations[item.page - 1] || 0;
    const controls = [
      `<button class="organizer-control" type="button" data-organizer-action="up" data-page="${item.page}" aria-label="将原第 ${item.page} 页上移"${index === 0 ? " disabled" : ""}>↑</button>`,
      `<button class="organizer-control" type="button" data-organizer-action="down" data-page="${item.page}" aria-label="将原第 ${item.page} 页下移"${index === organizerPages.length - 1 ? " disabled" : ""}>↓</button>`,
      `<button class="organizer-control" type="button" data-organizer-action="rotate" data-page="${item.page}" aria-label="将原第 ${item.page} 页顺时针旋转 90 度">↻</button>`,
      `<button class="organizer-control remove-page" type="button" data-organizer-action="remove" data-page="${item.page}" aria-label="移除原第 ${item.page} 页"${organizerPages.length === 1 ? " disabled" : ""}>×</button>`,
    ];
    return `<li class="organizer-card" draggable="true" data-page="${item.page}">
      <button class="organizer-thumb" type="button" data-organizer-action="select" data-page="${item.page}" aria-label="预览输出第 ${index + 1} 页，原第 ${item.page} 页">
        <span class="organizer-thumb-frame"><img data-preview-page="${index + 1}" alt="原第 ${item.page} 页预览"><span class="thumb-placeholder">${item.page}</span></span>
      </button>
      <div class="organizer-card-copy"><strong>输出第 ${index + 1} 页</strong><span>原第 ${item.page} 页</span><small>${rotation ? `已旋转 ${rotation}°` : "原始方向"}</small></div>
      <div class="organizer-controls">${controls.join("")}</div>
    </li>`;
  }).join("");

  organizerList.querySelectorAll(".organizer-card").forEach((card) => {
    if (organizerPreviewObserver) organizerPreviewObserver.observe(card);
    else loadOrganizerThumbnail(card.querySelector("img[data-preview-page]"));
  });

  organizerSequence.innerHTML = organizerPages.map((item, index) => {
    const rotation = organizerRotations[item.page - 1] || 0;
    return `<li>第 ${index + 1} 页 <span>← 原第 ${item.page} 页${rotation ? ` · 旋转 ${rotation}°` : ""}</span></li>`;
  }).join("");
}

async function loadOrganizerThumbnail(image) {
  if (!sourceFile || !image || image.dataset.loading === "true") return;
  const file = sourceFile;
  const generation = organizerPreviewGeneration;
  const page = Number(image.dataset.previewPage);
  const item = organizerPages[page - 1];
  if (!item) return;
  const key = organizerPreviewKey(item);
  const cachedUrl = organizerPreviewCache.get(key);
  if (cachedUrl) {
    image.src = cachedUrl;
    image.classList.add("loaded");
    return;
  }
  image.dataset.loading = "true";
  try {
    const response = await fetch("/api/organize/preview", {
      method: "POST",
      body: organizerFormData(page),
    });
    if (!response.ok) return await readError(response, "页面缩略图生成失败。");
    const blob = await response.blob();
    if (generation !== organizerPreviewGeneration || file !== sourceFile) return;
    const url = URL.createObjectURL(blob);
    organizerPreviewCache.set(key, url);
    image.src = url;
    image.classList.add("loaded");
  } catch (error) {
    const placeholder = image.closest(".organizer-thumb-frame");
    if (placeholder) placeholder.classList.add("preview-failed");
  } finally {
    image.dataset.loading = "false";
  }
}

async function renderOrganizerPreview() {
  if (!sourceFile || !organizerPages.length) {
    setEmpty("没有可预览的页面", "撤回移除页面或重新选择文件");
    pageLabel.textContent = "—";
    updatePager();
    return;
  }
  pageIndex = Math.min(pageIndex, organizerPages.length - 1);
  updatePager();
  const sequence = ++previewSequence;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  const item = organizerPages[pageIndex];
  setEmpty("正在生成整理预览", `输出第 ${pageIndex + 1} 页，原第 ${item.page} 页`);
  try {
    const response = await fetch("/api/organize/preview", {
      method: "POST",
      body: organizerFormData(pageIndex + 1),
    });
    if (!response.ok) return await readError(response, "页面整理预览生成失败。");
    const image = await response.blob();
    if (sequence !== previewSequence) return;
    previewUrl = URL.createObjectURL(image);
    const previewImage = document.createElement("img");
    previewImage.className = "preview-image";
    previewImage.alt = `输出第 ${pageIndex + 1} 页，原第 ${item.page} 页预览`;
    previewImage.src = previewUrl;
    pageWrap.replaceChildren(previewImage);
    pageLabel.textContent = `输出第 ${pageIndex + 1} 页（原第 ${item.page} 页），共 ${organizerPages.length} 页`;
    status.textContent = `正在预览原第 ${item.page} 页，可检查方向后继续整理。`;
  } catch (error) {
    if (sequence !== previewSequence) return;
    setEmpty("预览暂不可用", error.message);
    status.textContent = error.message;
  }
}

function renderExtractionOrder(pages = [], message = "", isError = false) {
  extractPageList.replaceChildren();
  if (pages.length) {
    pages.forEach((page, index) => {
      const item = document.createElement("li");
      item.textContent = `输出第 ${index + 1} 页，原 PDF 第 ${page} 页`;
      extractPageList.append(item);
    });
    return;
  }

  const item = document.createElement("li");
  item.className = isError ? "extract-order-message extract-order-error" : "extract-order-message";
  item.textContent = message;
  extractPageList.append(item);
}

async function loadExtractionInfo(sequence, fileSequence) {
  const file = sourceFile;
  const ranges = extractRanges.value.trim();
  if (!file || !totalPages || !ranges) return;
  try {
    const response = await fetch("/api/extract/info", {
      method: "POST",
      body: extractionFormData(false, file, ranges),
    });
    if (!response.ok) await readError(response, "无法解析页码范围。");
    const result = await response.json();
    if (sequence !== extractionSequence || fileSequence !== fileLoadSequence) return;
    if (!Array.isArray(result.pages) || !result.pages.length
      || result.pages.some((page) => !Number.isInteger(page) || page < 1 || page > totalPages)) {
      throw new Error("页码范围没有可提取的页面。");
    }
    extractedPages = result.pages;
    extractionValid = true;
    extractionError = "";
    renderExtractionOrder(extractedPages);
    updateExtractionControls();
    updatePager();
    if (activeTool === "extract") renderPreview();
  } catch (error) {
    if (sequence !== extractionSequence || fileSequence !== fileLoadSequence) return;
    extractedPages = [];
    extractionValid = false;
    extractionError = error.message;
    renderExtractionOrder([], error.message, true);
    updateExtractionControls();
    updatePager();
    if (activeTool === "extract") {
      setEmpty("无法读取提取范围", error.message);
      pageLabel.textContent = "—";
      status.textContent = error.message;
    }
  }
}

function scheduleExtractionInfo() {
  clearTimeout(extractionTimer);
  const sequence = ++extractionSequence;
  extractedPages = [];
  extractionValid = false;
  extractionError = "";
  const ranges = extractRanges.value.trim();
  renderExtractionOrder([], ranges ? "正在解析页码范围…" : "请输入页码范围。");
  updateExtractionControls();
  updatePager();
  previewSequence += 1;
  if (activeTool === "extract") {
    setEmpty(ranges ? "正在解析页码范围" : "请输入页码范围", ranges ? "请稍候" : "例如 5,1-3,5");
    pageLabel.textContent = "—";
  }
  if (!sourceFile || !totalPages || !ranges) return;
  status.textContent = "正在解析提取页序…";
  extractionTimer = setTimeout(() => loadExtractionInfo(sequence, fileLoadSequence), 180);
}

async function loadOutline(file = sourceFile) {
  const data = new FormData();
  data.append("file", file);
  const response = await fetch("/api/outline", { method: "POST", body: data });
  if (!response.ok) return readError(response, "无法读取 PDF 书签。");
  const result = await response.json();
  outline = normalizeOutline(result.outline);
  renderOutline();
  return outline.length;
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
  const sequence = ++fileLoadSequence;
  a4FileLoading = true;
  a4DownloadResult = "";
  clearTimeout(extractionTimer);
  extractionSequence += 1;
  organizerPreviewGeneration += 1;
  clearTimeout(previewTimer);
  previewSequence += 1;
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  revokeOrganizerPreviews();
  if (organizerPreviewObserver) organizerPreviewObserver.disconnect();
  sourceFile = file;
  totalPages = 0;
  splitRanges = [""];
  bookmarkSplitSequence += 1;
  bookmarkSplitItems = [];
  bookmarkSplitPageCount = 0;
  bookmarkSplitStatusState = "idle";
  bookmarkSplitError = "";
  bookmarkSplitSelectedIds = new Set();
  renderSplitRanges();
  rotateRanges.value = "";
  extractedPages = [];
  extractionValid = false;
  extractionError = "";
  extractRanges.value = "";
  renderExtractionOrder([], "读取文件后显示");
  outline = [];
  organizerPages = [];
  removedOrganizerPages = [];
  organizerRotations = [];
  pageIndex = 0;
  fileLabel.textContent = file.name;
  fileSubtitle.textContent = (file.size / 1024 / 1024).toFixed(2) + " MiB";
  pageCount.textContent = "读取中";
  download.disabled = true;
  addOutlineRoot.disabled = true;
  saveOutline.disabled = true;
  downloadOrganized.disabled = true;
  updateExtractionControls();
  updateA4Controls();
  updateRotationControls();
  undoPageRemoval.disabled = true;
  renderOutline();
  renderOrganizer();
  updatePager();
  setEmpty("正在读取 PDF", "请稍候");
  status.textContent = "正在读取页面信息…";
  try {
    const response = await fetch("/api/organize/info", { method: "POST", body: formData() });
    if (!response.ok) return await readError(response, "无法读取这个 PDF。");
    const result = await response.json();
    if (sequence !== fileLoadSequence) return;
    totalPages = result.page_count;
    if (!totalPages) throw new Error("该 PDF 没有页面。");
    a4FileLoading = false;
    updateA4Controls();
    organizerRotations = Array.from({ length: totalPages }, (_, index) => {
      const rotation = Number(result.rotations?.[index] || 0);
      return ((rotation % 360) + 360) % 360;
    });
    organizerPages = Array.from({ length: totalPages }, (_, index) => ({ page: index + 1 }));
    extractRanges.value = `1-${totalPages}`;
    renderExtractionOrder([], "正在解析页码范围…");
    pageCount.textContent = totalPages + " 页";
    pageLabel.textContent = "第 1 页，共 " + totalPages + " 页";
    download.disabled = false;
    addOutlineRoot.disabled = false;
    saveOutline.disabled = false;
    renderOrganizer();
    updatePager();
    updateExtractionControls();
    renderSplitRanges();
    if (activeTool === "split" && activeSplitMode() === "bookmark") refreshBookmarkSplitPreview();
    updateRotationControls();
    const extractionRequestSequence = ++extractionSequence;
    await loadExtractionInfo(extractionRequestSequence, sequence);
    if (sequence !== fileLoadSequence) return;
    status.textContent = "PDF 已就绪，正在生成预览…";
    if (activeTool !== "extract") renderPreview();
    const existing = await loadOutline(file);
    if (sequence !== fileLoadSequence) return;
    status.textContent = existing
      ? "已读取 " + existing + " 个一级书签，可直接编辑。"
      : "PDF 已就绪，可添加章节书签。";
  } catch (error) {
    if (sequence !== fileLoadSequence) return;
    a4FileLoading = false;
    totalPages = 0;
    updateA4Controls();
    pageCount.textContent = "无法读取";
    addOutlineRoot.disabled = true;
    saveOutline.disabled = true;
    extractionValid = false;
    extractedPages = [];
    extractionError = error.message;
    renderExtractionOrder([], error.message, true);
    updateExtractionControls();
    updateSplitControls();
    updateRotationControls();
    setEmpty("无法读取这个 PDF", "请检查文件是否完整且未加密");
    status.textContent = error.message;
  }
}

async function renderExtractionPreview() {
  if (!sourceFile || !totalPages) return;
  if (!extractionValid || !extractedPages.length) {
    const message = extractionError || (extractRanges.value.trim() ? "正在解析页码范围…" : "请输入页码范围。");
    setEmpty(extractionError ? "无法预览提取内容" : "等待有效的页码范围", message);
    pageLabel.textContent = "—";
    updatePager();
    return;
  }
  pageIndex = Math.min(pageIndex, extractedPages.length - 1);
  updatePager();
  const sequence = ++previewSequence;
  const file = sourceFile;
  const ranges = extractRanges.value.trim();
  const page = pageIndex + 1;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  const sourcePage = extractedPages[pageIndex];
  setEmpty("正在生成提取预览", `输出第 ${pageIndex + 1} 页，原 PDF 第 ${sourcePage} 页`);
  try {
    const response = await fetch("/api/extract/preview", {
      method: "POST",
      body: extractionFormData(true, file, ranges, page),
    });
    if (!response.ok) return await readError(response, "提取页面预览生成失败。");
    const image = await response.blob();
    if (sequence !== previewSequence || file !== sourceFile || ranges !== extractRanges.value.trim()) return;
    previewUrl = URL.createObjectURL(image);
    const previewImage = document.createElement("img");
    previewImage.className = "preview-image";
    previewImage.alt = `输出第 ${pageIndex + 1} 页，原 PDF 第 ${sourcePage} 页预览`;
    previewImage.src = previewUrl;
    pageWrap.replaceChildren(previewImage);
    pageLabel.textContent = `输出第 ${page} 页（原 PDF 第 ${sourcePage} 页），共 ${extractedPages.length} 页`;
    status.textContent = `正在预览原 PDF 第 ${sourcePage} 页，导出顺序已确认。`;
  } catch (error) {
    if (sequence !== previewSequence) return;
    setEmpty("预览暂不可用", error.message);
    status.textContent = error.message;
  }
}

async function renderSplitPreview() {
  const pages = splitPreviewPages();
  if (!pages.length) {
    ++previewSequence;
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
    if (activeSplitMode() === "bookmark") {
      if (bookmarkSplitStatusState === "error") {
        const message = bookmarkSplitError.includes("没有一级书签")
          ? "请切换到“手动输入范围”，按页码拆分 PDF。"
          : bookmarkSplitError || "请重新选择按章节书签拆分。";
        setEmpty(bookmarkSplitError.includes("没有一级书签") ? "没有一级书签" : "无法读取章节书签", message);
      } else if (bookmarkSplitStatusState === "loading" || bookmarkSplitStatusState === "idle") {
        setEmpty("正在读取章节书签", "读取完成后可预览待拆分页面。");
      } else if (!bookmarkSplitItems.length) {
        setEmpty("没有一级书签", "请切换到“手动输入范围”按页码拆分，或先为 PDF 添加一级章节书签。");
      } else {
        setEmpty("请选择章节书签", "勾选一个或多个章节后预览待拆分页面。");
      }
    } else {
      setEmpty("等待有效的拆分范围", "请填写一个或多个有效页码范围。");
    }
    pageLabel.textContent = "—";
    updatePager();
    return;
  }

  pageIndex = Math.min(pageIndex, pages.length - 1);
  updatePager();
  const sequence = ++previewSequence;
  const file = sourceFile;
  const selected = pages[pageIndex];
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  setEmpty("正在生成拆分预览", `ZIP 中第 ${selected.pdf} 个 PDF · 第 ${selected.page} 页 · 原 PDF 第 ${selected.sourcePage} 页`);
  try {
    const response = await fetch("/api/extract/preview", {
      method: "POST",
      body: extractionFormData(true, file, String(selected.sourcePage), 1),
    });
    if (!response.ok) return await readError(response, "拆分页面预览生成失败。");
    const image = await response.blob();
    if (sequence !== previewSequence || file !== sourceFile || activeTool !== "split") return;
    previewUrl = URL.createObjectURL(image);
    const previewImage = document.createElement("img");
    previewImage.className = "preview-image";
    previewImage.alt = `ZIP 中第 ${selected.pdf} 个 PDF，第 ${selected.page} 页，原 PDF 第 ${selected.sourcePage} 页预览`;
    previewImage.src = previewUrl;
    pageWrap.replaceChildren(previewImage);
    pageLabel.textContent = `ZIP 中第 ${selected.pdf} 个 PDF · 第 ${selected.page} 页（原 PDF 第 ${selected.sourcePage} 页）`;
    status.textContent = `正在预览原 PDF 第 ${selected.sourcePage} 页；这是 ZIP 中第 ${selected.pdf} 个 PDF 的第 ${selected.page} 页。`;
  } catch (error) {
    if (sequence !== previewSequence || activeTool !== "split") return;
    setEmpty("预览暂不可用", error.message);
    status.textContent = error.message;
  }
}

async function renderPreview() {
  if (activeTool === "merge") return renderMergePreview();
  if (!sourceFile || !totalPages) return;
  if (activeTool === "extract") return renderExtractionPreview();
  if (activeTool === "split") return renderSplitPreview();
  if (activeTool === "organizer") return renderOrganizerPreview();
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
  fileInput.multiple = tool === "merge";
  introEyebrow.lastChild.textContent = tool === "metadata"
    ? " PDF 元数据" : tool === "merge" ? " 合并 PDF" : tool === "rotate" ? " 旋转页面" : tool === "duplex" ? " 双面扫描" : tool === "a4" ? " A4 打印副本" : tool === "extract" ? " 提取页面" : " 页面整理";
  introTitle.textContent = tool === "metadata"
    ? "查看与编辑 PDF 元数据" : tool === "merge" ? "按顺序合并 PDF 文件" : tool === "rotate" ? "按页码旋转 PDF 页面" : tool === "duplex" ? "重组双面扫描 PDF" : tool === "a4" ? "生成适合打印的 A4 PDF" : tool === "extract" ? "按顺序提取 PDF 页面" : "整理 PDF 页面顺序";
  introDescription.textContent = tool === "metadata"
    ? "读取 PDF 文档信息，勾选需要修改的字段并下载副本。"
    : tool === "merge"
      ? "添加多个 PDF 并调整文件顺序，合并后一次下载。文件只在本机处理。"
      : tool === "rotate"
        ? "选择页码范围和旋转角度，导出旋转后的 PDF。文件只在本机处理。"
        : tool === "duplex"
          ? "分别选择正面和背面扫描件，按扫描顺序交错合并。文件只在本机处理。"
          : tool === "a4"
            ? "将每页等比例缩放并居中放入 A4 纸张，可选择纵向或横向。文件只在本机处理。"
            : tool === "extract"
              ? "输入页码范围并按指定顺序提取页面，可重复选择。文件只在本机处理。"
            : "拖动页面调整顺序，旋转方向或移除多余页面。文件只在本机处理。";
  uploadPanel.hidden = tool === "metadata" || tool === "duplex";
  previewPanel.hidden = tool === "metadata" || tool === "duplex";
  document.querySelectorAll(".tool-tab").forEach((button) => {
    const active = button.dataset.tool === tool;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll("[data-tool-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.toolPanel !== tool;
  });
  previewTitle.textContent = tool === "outline"
    ? "检查章节目标页"
    : tool === "organizer" ? "检查整理后的页面"
      : tool === "extract" ? "检查提取页面顺序"
        : tool === "split" ? "检查待拆分页面"
          : tool === "rotate" ? "检查待旋转页面"
            : tool === "merge" ? "检查待合并文件"
              : tool === "a4" ? "查看原 PDF 页面" : "检查页码位置";
  previewFoot.textContent = tool === "a4"
    ? "此处预览原 PDF 页面；A4 适配效果请在下载的打印副本中查看。"
    : "预览采用所选页面的实际尺寸与方向";
  updateUploadLabel();
  if (sourceFile && tool === "organizer") renderOrganizer();
  updateExtractionControls();
  updateA4Controls();
  updateDuplexControls();
  pageIndex = Math.min(pageIndex, Math.max(pageCountForActiveTool() - 1, 0));
  updatePager();
  if (sourceFile && tool !== "metadata" && tool !== "organizer" && tool !== "extract" && tool !== "split" && tool !== "duplex") {
    pageCount.textContent = tool === "a4" && !totalPages
      ? a4FileLoading ? "读取中" : "无法读取"
      : `${totalPages} 页`;
  }
  if (tool === "split") {
    updateSplitControls();
    if (activeSplitMode() === "bookmark") refreshBookmarkSplitPreview();
  }
  if (tool === "rotate") updateRotationControls();
  if (tool === "merge") {
    showMergePreview();
    if (mergeFiles.length && mergeInfoStatus !== "ready") refreshMergeInfo();
  } else if (sourceFile && tool !== "metadata") {
    renderPreview();
  }
}

function siblingCollection(path) {
  const parts = pathParts(path);
  return parts.length === 1 ? outline : outline[parts[0]].children;
}

function updateOutlineTarget(input, { title, page } = {}) {
  const row = input.closest(".outline-row");
  const target = row?.querySelector(".outline-target");
  if (!target) return;
  if (title !== undefined) target.querySelector("strong").textContent = title;
  if (page !== undefined) {
    target.title = `跳转到第 ${page} 页`;
    target.querySelector("span:last-child").textContent = `第 ${page} 页`;
  }
}

fileInput.addEventListener("change", () => {
  const selectedFiles = Array.from(fileInput.files);
  fileInput.value = "";
  if (activeTool === "merge") addMergeFiles(selectedFiles);
  else if (activeTool !== "duplex") loadFile(selectedFiles[0]);
});
duplexFrontInput.addEventListener("change", () => {
  duplexFrontFile = duplexFrontInput.files[0] || null;
  refreshDuplexInfo();
});
duplexBackInput.addEventListener("change", () => {
  duplexBackFile = duplexBackInput.files[0] || null;
  refreshDuplexInfo();
});
metadataInput.addEventListener("change", () => {
  const file = metadataInput.files[0] || null;
  metadataInput.value = "";
  selectMetadataFile(file);
});
metadataEditList.addEventListener("change", (event) => {
  if (event.target.matches("input[data-metadata-enabled]")) updateMetadataControls();
});
duplexReverseBack.addEventListener("change", refreshDuplexInfo);
a4OrientationInputs.forEach((input) => input.addEventListener("change", () => {
  a4DownloadResult = "";
  updateA4Controls();
}));
uploadArea.addEventListener("dragover", (event) => {
  event.preventDefault();
  uploadArea.classList.add("dragging");
});
uploadArea.addEventListener("dragleave", () => uploadArea.classList.remove("dragging"));
uploadArea.addEventListener("drop", (event) => {
  event.preventDefault();
  uploadArea.classList.remove("dragging");
  if (activeTool === "merge") addMergeFiles(event.dataTransfer.files);
  else if (activeTool !== "duplex") loadFile(event.dataTransfer.files[0]);
});

document.querySelectorAll(".tool-tab").forEach((button) => {
  button.addEventListener("click", () => setTool(button.dataset.tool));
});

mergeFilesList.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-merge-action]");
  if (!button || mergeDownloading) return;
  const index = Number(button.dataset.mergeIndex);
  const action = button.dataset.mergeAction;
  if (!Number.isInteger(index) || !mergeFiles[index]) return;
  if (action === "remove") {
    mergeFiles.splice(index, 1);
  } else if (action === "up" && index > 0) {
    moveMergeFile(index, index - 1);
    return;
  } else if (action === "down" && index < mergeFiles.length - 1) {
    moveMergeFile(index, index + 1);
    return;
  } else {
    return;
  }
  renderMergeFiles();
  refreshMergeInfo();
});

mergeFilesList.addEventListener("dragstart", (event) => {
  if (mergeDownloading) return;
  const row = event.target.closest(".merge-file-row");
  if (!row) return;
  const index = Number(row.dataset.mergeFileIndex);
  if (!Number.isInteger(index) || !mergeFiles[index]) return;
  draggedMergeFile = mergeFiles[index];
  row.classList.add("dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", String(index));
});

mergeFilesList.addEventListener("dragover", (event) => {
  if (!draggedMergeFile || !event.target.closest(".merge-file-row")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
});

mergeFilesList.addEventListener("drop", (event) => {
  const row = event.target.closest(".merge-file-row");
  if (!row || !draggedMergeFile) return;
  event.preventDefault();
  const from = mergeFiles.indexOf(draggedMergeFile);
  const target = Number(row.dataset.mergeFileIndex);
  if (from < 0 || !Number.isInteger(target)) return;
  const bounds = row.getBoundingClientRect();
  let to = target + (event.clientY >= bounds.top + bounds.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  draggedMergeFile = null;
  mergeFilesList.querySelectorAll(".dragging").forEach((item) => item.classList.remove("dragging"));
  moveMergeFile(from, to);
});

mergeFilesList.addEventListener("dragend", () => {
  draggedMergeFile = null;
  mergeFilesList.querySelectorAll(".dragging").forEach((item) => item.classList.remove("dragging"));
});

mergeOrderModeInput.addEventListener("change", () => {
  if (mergeDownloading) return;
  mergeOrderMode = mergeOrderModeInput.value === "pages" ? "pages" : "files";
  mergePageOrganizer.hidden = mergeOrderMode !== "pages";
  mergeHelp.textContent = mergeOrderMode === "pages"
    ? "可拖动页面卡片或使用箭头调整任意页面顺序；页面不会被移除或重复。"
    : "按上方文件列表顺序合并；可拖动文件或使用箭头调整顺序。";
  updateMergeControls();
  if (activeTool === "merge") renderPreview();
});

mergePagesList.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-merge-page-action]");
  if (!button || button.disabled || mergeDownloading) return;
  const index = Number(button.dataset.mergePageIndex);
  const action = button.dataset.mergePageAction;
  if (!Number.isInteger(index) || !mergePages[index]) return;
  if (action === "select") {
    pageIndex = index;
    renderMergePages();
    if (activeTool === "merge") renderPreview();
    return;
  }
  if (action === "up") {
    moveMergePage(index, index - 1);
  } else if (action === "down") {
    moveMergePage(index, index + 1);
  }
});

mergePagesList.addEventListener("dragstart", (event) => {
  if (mergeDownloading) return;
  const row = event.target.closest(".merge-page-row");
  if (!row) return;
  const index = Number(row.dataset.mergePageIndex);
  if (!Number.isInteger(index) || !mergePages[index]) return;
  draggedMergePage = index;
  row.classList.add("dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", String(index));
});

mergePagesList.addEventListener("dragover", (event) => {
  if (draggedMergePage === null || !event.target.closest(".merge-page-row")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
});

mergePagesList.addEventListener("drop", (event) => {
  const row = event.target.closest(".merge-page-row");
  if (!row || draggedMergePage === null) return;
  event.preventDefault();
  const from = draggedMergePage;
  const target = Number(row.dataset.mergePageIndex);
  if (!Number.isInteger(target)) return;
  const bounds = row.getBoundingClientRect();
  let to = target + (event.clientY >= bounds.top + bounds.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  draggedMergePage = null;
  mergePagesList.querySelectorAll(".dragging").forEach((item) => item.classList.remove("dragging"));
  moveMergePage(from, to);
});

mergePagesList.addEventListener("dragend", () => {
  draggedMergePage = null;
  mergePagesList.querySelectorAll(".dragging").forEach((item) => item.classList.remove("dragging"));
});

resetMergePages.addEventListener("click", () => {
  if (mergeDownloading || mergeInfoStatus !== "ready") return;
  const selected = mergePages[pageIndex];
  setMergePages(defaultMergePages(), selected);
  renderMergeFiles();
  if (activeTool === "merge") renderPreview();
});

addSplitRange.addEventListener("click", () => {
  splitRanges.push("");
  renderSplitRanges();
  if (activeTool === "split") renderPreview();
  splitRangeList.querySelector(".split-range-row:last-child input")?.focus();
});

splitRangeList.addEventListener("input", (event) => {
  const input = event.target.closest("input[data-split-index]");
  if (!input) return;
  splitRanges[Number(input.dataset.splitIndex)] = input.value;
  updateSplitControls();
  if (activeTool === "split") renderPreview();
});

splitRangeList.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-split-remove]");
  if (!button) return;
  splitRanges.splice(Number(button.dataset.splitRemove), 1);
  renderSplitRanges();
  if (activeTool === "split") renderPreview();
});

splitModeInputs.forEach((input) => {
  input.addEventListener("change", () => {
    updateSplitControls();
    if (activeTool === "split") {
      if (activeSplitMode() === "bookmark") refreshBookmarkSplitPreview();
      renderPreview();
    }
  });
});

bookmarkSplitItemsList.addEventListener("change", (event) => {
  const checkbox = event.target.closest("input[data-bookmark-item-id]");
  if (!checkbox) return;
  const itemId = checkbox.dataset.bookmarkItemId;
  if (checkbox.checked) bookmarkSplitSelectedIds.add(itemId);
  else bookmarkSplitSelectedIds.delete(itemId);
  updateSplitControls();
  if (activeTool === "split") renderPreview();
});

pagesPerFile.addEventListener("input", () => {
  updateSplitControls();
  if (activeTool === "split") renderPreview();
});

document.querySelectorAll('input[name="position"], input[name="format"]').forEach((input) => {
  input.addEventListener("change", schedulePreview);
});
document.querySelectorAll("#start, #skip").forEach((input) => {
  input.addEventListener("input", schedulePreview);
});
extractRanges.addEventListener("input", scheduleExtractionInfo);
rotateRanges.addEventListener("input", updateRotationControls);
rotateAngleInputs.forEach((input) => input.addEventListener("change", updateRotationControls));
previous.addEventListener("click", () => {
  if (pageIndex > 0) {
    pageIndex -= 1;
    updatePager();
    renderPreview();
  }
});
next.addEventListener("click", () => {
  const pageCountForTool = pageCountForActiveTool();
  if (pageIndex + 1 < pageCountForTool) {
    pageIndex += 1;
    updatePager();
    renderPreview();
  }
});

function moveOrganizerPage(from, to) {
  if (from < 0 || from >= organizerPages.length || to < 0 || to >= organizerPages.length || from === to) return;
  const selectedPage = organizerPages[pageIndex]?.page;
  const [moved] = organizerPages.splice(from, 1);
  organizerPages.splice(to, 0, moved);
  pageIndex = Math.max(0, organizerPages.findIndex((item) => item.page === selectedPage));
  renderOrganizer();
  if (activeTool === "organizer") renderPreview();
}

organizerList.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-organizer-action]");
  if (!button || button.disabled) return;
  const page = Number(button.dataset.page);
  const index = organizerPages.findIndex((item) => item.page === page);
  const action = button.dataset.organizerAction;
  if (index < 0) return;

  if (action === "select") {
    pageIndex = index;
  } else if (action === "up" || action === "down") {
    moveOrganizerPage(index, index + (action === "up" ? -1 : 1));
    return;
  } else if (action === "rotate") {
    organizerRotations[page - 1] = (organizerRotations[page - 1] + 90) % 360;
  } else if (action === "remove" && organizerPages.length > 1) {
    const selectedPage = organizerPages[pageIndex]?.page;
    removedOrganizerPages.push({ item: organizerPages.splice(index, 1)[0], index });
    pageIndex = organizerPages.findIndex((item) => item.page === selectedPage);
    if (pageIndex < 0) pageIndex = Math.min(index, organizerPages.length - 1);
  }
  renderOrganizer();
  if (activeTool === "organizer") renderPreview();
});

organizerList.addEventListener("dragstart", (event) => {
  const card = event.target.closest(".organizer-card");
  if (!card) return;
  draggedOrganizerPage = Number(card.dataset.page);
  card.classList.add("dragging-page");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", String(draggedOrganizerPage));
});

organizerList.addEventListener("dragover", (event) => {
  if (event.target.closest(".organizer-card")) event.preventDefault();
});

organizerList.addEventListener("drop", (event) => {
  const card = event.target.closest(".organizer-card");
  if (!card || draggedOrganizerPage === null) return;
  event.preventDefault();
  const from = organizerPages.findIndex((item) => item.page === draggedOrganizerPage);
  const target = organizerPages.findIndex((item) => item.page === Number(card.dataset.page));
  const bounds = card.getBoundingClientRect();
  let to = target + (event.clientY >= bounds.top + bounds.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  draggedOrganizerPage = null;
  moveOrganizerPage(from, to);
});

organizerList.addEventListener("dragend", () => {
  draggedOrganizerPage = null;
  organizerList.querySelectorAll(".dragging-page").forEach((card) => card.classList.remove("dragging-page"));
});

undoPageRemoval.addEventListener("click", () => {
  const removed = removedOrganizerPages.pop();
  if (!removed) return;
  const selectedPage = organizerPages[pageIndex]?.page;
  organizerPages.splice(Math.min(removed.index, organizerPages.length), 0, removed.item);
  pageIndex = organizerPages.findIndex((item) => item.page === selectedPage);
  if (pageIndex < 0) pageIndex = Math.min(removed.index, organizerPages.length - 1);
  renderOrganizer();
  if (activeTool === "organizer") renderPreview();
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
  if (input.dataset.edit === "title") {
    item.title = input.value;
    updateOutlineTarget(input, { title: input.value });
  }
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
    updateOutlineTarget(input, { page });
  } else {
    item.title = input.value;
  }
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
  clearTimeout(previewTimer);
  previewTimer = null;
  previewSequence += 1;
  download.disabled = true;
  status.textContent = "正在生成可下载文件…";
  try {
    const response = await fetch("/api/number-pages", { method: "POST", body: formData() });
    if (!response.ok) return await readError(response, "PDF 导出失败。");
    const pdf = await response.blob();
    startDownload(pdf, "已编号_" + sourceFile.name);
    status.textContent = "已下载带页码的 PDF，原文件保持不变。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    download.disabled = false;
  }
});

downloadExtracted.addEventListener("click", async () => {
  if (!sourceFile || !extractionValid || !extractedPages.length || extractionDownloadInProgress) return;
  const file = sourceFile;
  const ranges = extractRanges.value.trim();
  const fileSequence = fileLoadSequence;
  const selectionSequence = extractionSequence;
  extractionDownloadInProgress = true;
  updateExtractionControls();
  status.textContent = "正在按显示顺序提取页面…";
  try {
    const response = await fetch("/api/extract/download", {
      method: "POST",
      body: extractionFormData(false, file, ranges),
    });
    if (!response.ok) return await readError(response, "提取 PDF 导出失败。");
    const pdf = await response.blob();
    const selectionIsCurrent = fileSequence === fileLoadSequence
      && file === sourceFile
      && selectionSequence === extractionSequence
      && ranges === extractRanges.value.trim()
      && extractionValid
      && extractedPages.length > 0;
    if (!selectionIsCurrent) {
      if (fileSequence === fileLoadSequence && file === sourceFile) {
        status.textContent = "页码范围已更改，请按当前范围重新下载。";
      }
      return;
    }
    startDownload(pdf, "已提取_" + file.name);
    status.textContent = "已下载提取后的 PDF，原文件保持不变。";
  } catch (error) {
    if (fileSequence === fileLoadSequence) status.textContent = error.message;
  } finally {
    extractionDownloadInProgress = false;
    updateExtractionControls();
  }
});

downloadSplit.addEventListener("click", async () => {
  const mode = activeSplitMode();
  const batchError = pagesPerFileError();
  const ranges = mode === "manual" ? [...splitRanges] : [];
  const errors = ranges.map(splitRangeError);
  const bookmarkItemIds = mode === "bookmark" ? selectedBookmarkSplitItems().map((item) => item.id) : [];
  if (!sourceFile || !totalPages) return;
  if (mode === "fixed" && batchError) {
    updateSplitControls();
    return;
  }
  if (mode === "manual" && (!ranges.length || errors.some(Boolean))) {
    updateSplitControls();
    return;
  }
  if (mode === "bookmark" && (bookmarkSplitStatusState !== "ready" || !bookmarkItemIds.length)) {
    updateSplitControls();
    return;
  }

  const file = sourceFile;
  const count = Number(pagesPerFile.value.trim());
  const fileSequence = fileLoadSequence;
  splitDownloading = true;
  updateSplitControls();
  status.textContent = mode === "fixed"
    ? "正在按每卷页数拆分 PDF 并打包 ZIP…"
    : mode === "bookmark" ? "正在按章节书签拆分 PDF 并打包 ZIP…"
      : "正在按页码范围拆分 PDF 并打包 ZIP…";
  try {
    const endpoint = mode === "fixed" ? "/api/batch-split/download"
      : mode === "bookmark" ? "/api/split/bookmarks/download" : "/api/split/download";
    const body = mode === "fixed" ? batchSplitFormData(file, count)
      : mode === "bookmark" ? bookmarkSplitFormData(file, bookmarkItemIds)
        : splitFormData(file, ranges);
    const response = await fetch(endpoint, {
      method: "POST",
      body,
    });
    if (!response.ok) return await readError(response, "PDF 拆分导出失败。");
    const archive = await response.blob();
    const baseName = file.name.replace(/\.pdf$/i, "") || "文档";
    const downloadName = mode === "bookmark"
      ? `已拆分章节_${baseName}.zip` : `已拆分_${baseName}.zip`;
    startDownload(archive, downloadName);
    if (fileSequence === fileLoadSequence) status.textContent = "已下载拆分后的 PDF ZIP，原文件保持不变。";
  } catch (error) {
    if (fileSequence === fileLoadSequence) status.textContent = error.message;
  } finally {
    splitDownloading = false;
    updateSplitControls();
  }
});

downloadRotated.addEventListener("click", async () => {
  const { error } = rotationRangeSelection(rotateRanges.value);
  if (!sourceFile || !totalPages || error || rotationDownloading) {
    updateRotationControls();
    return;
  }
  const file = sourceFile;
  const fileSequence = fileLoadSequence;
  const data = new FormData();
  data.append("file", file);
  data.append("ranges", rotateRanges.value.trim());
  data.append("angle", document.querySelector('input[name="rotate-angle"]:checked').value);
  rotationDownloading = true;
  updateRotationControls();
  status.textContent = "正在旋转指定页面并生成 PDF…";
  try {
    const response = await fetch("/api/rotate/download", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "PDF 页面旋转失败。");
    const pdf = await response.blob();
    startDownload(pdf, "已旋转_" + file.name);
    if (fileSequence === fileLoadSequence) status.textContent = "已下载旋转后的 PDF，原文件保持不变。";
  } catch (error) {
    if (fileSequence === fileLoadSequence) status.textContent = error.message;
  } finally {
    rotationDownloading = false;
    updateRotationControls();
  }
});

downloadA4.addEventListener("click", async () => {
  if (!sourceFile || !totalPages || a4FileLoading || a4Downloading) {
    updateA4Controls();
    return;
  }
  const file = sourceFile;
  const fileSequence = fileLoadSequence;
  const data = new FormData();
  data.append("file", file);
  data.append("orientation", a4OrientationInputs.find((input) => input.checked).value);
  a4Downloading = true;
  a4DownloadResult = "";
  updateA4Controls();
  status.textContent = "正在生成 A4 打印副本…";
  try {
    const response = await fetch("/api/a4/download", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "A4 打印副本生成失败。");
    const pdf = await response.blob();
    startDownload(pdf, "A4打印副本_" + file.name);
    if (fileSequence === fileLoadSequence) {
      a4DownloadResult = "已下载 A4 打印副本，原文件保持不变。";
      status.textContent = "已下载 A4 打印副本，原文件保持不变。";
    }
  } catch (error) {
    if (fileSequence === fileLoadSequence) {
      a4DownloadResult = error.message;
      status.textContent = error.message;
    }
  } finally {
    a4Downloading = false;
    updateA4Controls();
  }
});

saveOutline.addEventListener("click", async () => {
  if (!sourceFile || !totalPages) return;
  if (outline.length === 0) {
    status.textContent = "目录不能为空，请至少添加一个章节书签。";
    return;
  }
  const entries = outline.flatMap((entry) => [entry, ...entry.children]);
  if (entries.some((entry) => !entry.title.trim())) {
    status.textContent = "书签标题不能为空，请填写所有章节标题。";
    return;
  }
  if (entries.some((entry) => !Number.isInteger(Number(entry.page)) || Number(entry.page) < 1 || Number(entry.page) > totalPages)) {
    status.textContent = `目标页码须在 1 到 ${totalPages} 之间，请检查所有章节。`;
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
    startDownload(pdf, "已添加章节书签_" + sourceFile.name);
    status.textContent = "已下载带章节书签的 PDF，原文件保持不变。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    saveOutline.disabled = false;
  }
});

downloadOrganized.addEventListener("click", async () => {
  if (!sourceFile || !organizerPages.length) return;
  downloadOrganized.disabled = true;
  status.textContent = "正在按最终页面顺序导出 PDF…";
  try {
    const response = await fetch("/api/organize/download", {
      method: "POST",
      body: organizerFormData(1),
    });
    if (!response.ok) return await readError(response, "页面整理 PDF 导出失败。");
    const pdf = await response.blob();
    startDownload(pdf, "已整理_" + sourceFile.name);
    status.textContent = "已下载整理后的 PDF，原文件保持不变。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    downloadOrganized.disabled = !organizerPages.length;
  }
});

downloadMerged.addEventListener("click", async () => {
  const files = [...mergeFiles];
  const pages = mergeOrderMode === "pages" ? [...mergePages] : null;
  if (files.length < 2 || !mergeOutputPages().length || mergeInfoStatus !== "ready") return;
  const totalBytes = files.reduce((total, item) => total + item.file.size, 0);
  if (totalBytes > 50 * 1024 * 1024) return;
  mergeDownloading = true;
  renderMergeFiles();
  status.textContent = "正在按列表顺序合并 PDF…";
  try {
    const response = await fetch("/api/merge/download", {
      method: "POST",
      body: mergeFormData(files, pages),
    });
    if (!response.ok) return await readError(response, "PDF 合并失败。");
    const pdf = await response.blob();
    startDownload(pdf, "已合并_合并文档.pdf");
    status.textContent = "已下载合并后的 PDF。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    mergeDownloading = false;
    renderMergeFiles();
  }
});

downloadDuplex.addEventListener("click", async () => {
  if (!duplexFrontFile || !duplexBackFile || !duplexInfo || duplexDownloading) return;
  const data = new FormData();
  data.append("front", duplexFrontFile, duplexFrontFile.name);
  data.append("back", duplexBackFile, duplexBackFile.name);
  data.append("reverse_back", String(duplexReverseBack.checked));
  duplexDownloading = true;
  updateDuplexControls();
  status.textContent = "正在按显示顺序重组双面扫描 PDF…";
  try {
    const response = await fetch("/api/duplex/download", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "双面扫描 PDF 重组失败。");
    const pdf = await response.blob();
    startDownload(pdf, "双面扫描重组结果.pdf");
    status.textContent = "已下载重组后的 PDF，原文件保持不变。";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    duplexDownloading = false;
    updateDuplexControls();
  }
});

downloadMetadata.addEventListener("click", async () => {
  if (!metadataFile || !metadataValues || metadataLoading || metadataDownloading) return;
  const selectedFields = metadataFieldDefinitions.filter((field) => (
    metadataEditList.querySelector(`input[data-metadata-enabled="${field.key}"]`)?.checked
  ));
  if (!selectedFields.length) {
    metadataMessage.textContent = "请至少勾选一个要修改的字段。";
    return;
  }
  const updates = {};
  for (const field of selectedFields) {
    const input = metadataEditList.querySelector(`[data-metadata-value="${field.key}"]`);
    const value = input.value;
    if (!value.trim()) {
      metadataMessage.textContent = `“${field.label}”的新值不能为空或仅包含空白字符。`;
      input.focus();
      return;
    }
    updates[field.key] = value;
  }

  const file = metadataFile;
  const sequence = metadataInfoSequence;
  const data = new FormData();
  data.append("file", file, file.name);
  data.append("updates", JSON.stringify(updates));
  metadataDownloading = true;
  updateMetadataControls();
  metadataMessage.textContent = "正在写入元数据并生成 PDF…";
  try {
    const response = await fetch("/api/metadata/edit", { method: "POST", body: data });
    if (!response.ok) return await readError(response, "PDF 元数据修改失败。");
    const pdf = await response.blob();
    startDownload(pdf, `已修改元数据_${file.name}`);
    if (sequence === metadataInfoSequence) metadataMessage.textContent = "已下载修改后的 PDF，原文件保持不变。";
  } catch (error) {
    if (sequence === metadataInfoSequence) {
      metadataMessage.textContent = error instanceof TypeError
        ? "下载 PDF 失败，请检查网络后重试。"
        : error.message || "PDF 元数据修改失败，请重试。";
    }
  } finally {
    metadataDownloading = false;
    updateMetadataControls();
  }
});
