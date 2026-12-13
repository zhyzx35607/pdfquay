import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import vm from "node:vm";

class Element {
  constructor(tagName = "div") {
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.listeners = new Map();
    this.classList = {
      add() {},
      remove() {},
      toggle() {},
    };
    this.disabled = false;
    this.hidden = false;
    this.value = "";
    this.textContent = "";
    this.scrollTop = 0;
  }

  addEventListener(type, listener) {
    this.listeners.set(type, listener);
  }

  append(...items) {
    for (const item of items) {
      this.children.push(...(item.fragment ? item.children : [item]));
    }
  }

  replaceChildren(...items) {
    this.children = [];
    this.append(...items);
  }

  setAttribute(name, value) {
    this.attributes[name] = value;
  }

  removeAttribute(name) {
    delete this.attributes[name];
  }

  closest(selector) {
    return selector === "button[data-action]" && this.tagName === "BUTTON" ? this : null;
  }

  click() {
    if (this.tagName === "A") downloads.push({ href: this.href, name: this.download });
  }

  remove() {}
}

const [baseUrl, sourcePath, outputPath] = process.argv.slice(2);
assert.ok(baseUrl && sourcePath && outputPath, "Usage: node web_ui_extract_smoke.mjs URL SOURCE.pdf OUTPUT.pdf");
const base = new URL(baseUrl);
const page = await fetch(new URL("/", base));
assert.equal(page.status, 200);
const html = await page.text();
assert.match(html, /id="page-selection"/);
assert.match(html, /id="selection-list"/);
assert.match(html, /id="extract-download"/);
const scriptResponse = await fetch(new URL("/static/app.js", base));
assert.equal(scriptResponse.status, 200);
const script = await scriptResponse.text();

const ids = new Map();
for (const id of [
  "file-input", "upload-area", "file-label", "file-subtitle", "page-wrap", "page-count",
  "page-label", "preview-title", "prev", "next", "download", "add-outline-root",
  "save-outline", "outline-list", "page-selection", "selection-error", "selection-count",
  "selection-list", "extract-download", "status", "start", "skip",
]) ids.set(id, new Element(id === "file-input" ? "input" : "div"));
ids.get("file-input").files = [];
ids.get("start").value = "1";
ids.get("skip").value = "0";
const toolTabs = ["numbers", "extract", "outline"].map((tool) => {
  const button = new Element("button");
  button.dataset.tool = tool;
  return button;
});
const toolPanels = ["numbers", "extract", "outline"].map((tool) => {
  const panel = new Element();
  panel.dataset.toolPanel = tool;
  return panel;
});
const positionRadio = { value: "center" };
const formatRadio = { value: "number" };
const document = {
  body: new Element("body"),
  querySelector(selector) {
    if (selector.startsWith("#")) return ids.get(selector.slice(1));
    if (selector === 'input[name="position"]:checked') return positionRadio;
    if (selector === 'input[name="format"]:checked') return formatRadio;
    throw new Error(`Unexpected selector: ${selector}`);
  },
  querySelectorAll(selector) {
    if (selector === ".tool-tab") return toolTabs;
    if (selector === "[data-tool-panel]") return toolPanels;
    if (selector === 'input[name="position"], input[name="format"]') return [];
    if (selector === "#start, #skip") return [ids.get("start"), ids.get("skip")];
    throw new Error(`Unexpected selector list: ${selector}`);
  },
  createElement(tagName) {
    return new Element(tagName);
  },
  createDocumentFragment() {
    const fragment = new Element();
    fragment.fragment = true;
    return fragment;
  },
};
const objectUrls = new Map();
const downloads = [];
let objectUrlCount = 0;
const pending = new Set();
const browserFetch = (resource, options) => {
  const request = fetch(new URL(resource, base), options);
  const tracked = request.finally(() => pending.delete(tracked));
  pending.add(tracked);
  return tracked;
};
const context = {
  document,
  fetch: browserFetch,
  FormData,
  URL: {
    createObjectURL(blob) {
      const key = `blob:smoke-${++objectUrlCount}`;
      objectUrls.set(key, blob);
      return key;
    },
    revokeObjectURL() {},
  },
  setTimeout() {
    return 0;
  },
  clearTimeout() {},
};
vm.runInNewContext(script, context, { filename: "app.js" });

async function settleRequests() {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    await Promise.all([...pending]);
    await new Promise((resolve) => setImmediate(resolve));
    if (!pending.size) return;
  }
  throw new Error("Frontend requests did not settle");
}

const sourceBytes = await readFile(sourcePath);
const sourceFile = new File([sourceBytes], "four-page-source.pdf", { type: "application/pdf" });
ids.get("file-input").files = [sourceFile];
await ids.get("file-input").listeners.get("change")();
await settleRequests();
assert.equal(ids.get("page-count").textContent, "4 页");

await toolTabs[1].listeners.get("click")();
await settleRequests();
ids.get("page-selection").value = "1,3-4";
ids.get("page-selection").listeners.get("input")();
await settleRequests();
assert.equal(ids.get("selection-count").textContent, "已选择 3 页");

const movePageFourUp = ids.get("selection-list").children[2].children[1].children[0];
assert.equal(movePageFourUp.dataset.action, "up");
ids.get("selection-list").listeners.get("click")({ target: movePageFourUp });
await settleRequests();
assert.equal(ids.get("page-selection").value, "1,4,3");

await ids.get("extract-download").listeners.get("click")();
await settleRequests();
assert.match(ids.get("status").textContent, /共 3 页/);
assert.equal(downloads.length, 1);
assert.equal(downloads[0].name, "已提取_four-page-source.pdf");
const blob = objectUrls.get(downloads[0].href);
assert.ok(blob, "The UI did not create a download blob");
await writeFile(outputPath, Buffer.from(await blob.arrayBuffer()));
console.log("Web UI extracted and downloaded pages in order 1,4,3");
