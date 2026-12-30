// A card's editor where its modules can't be loaded, as on a page left open while the files changed:
// node outdated-editor.mjs <cards directory> <mode>
// `import`: editors.js asks now-card.js for what it lacks; each card must answer with the advice to
// restart and reload, the real message below it. `register`: editors.js loads but fails once while
// registering; that error stays Home Assistant's to show, and the next try works.

import path from "node:path";
import { pathToFileURL } from "node:url";

const [cardsDir, mode] = process.argv.slice(2);
const registry = new Map();
const element = () => ({ addEventListener() {} });

globalThis.HTMLElement = class {
  attachShadow() {
    const found = element();
    this.shadowRoot = { innerHTML: "", querySelector: () => found };
  }
};
globalThis.customElements = {
  define: (name, cls) => registry.set(name, cls),
  get: (name) => registry.get(name),
};
globalThis.window = { customElements: globalThis.customElements, addEventListener() {} };
globalThis.document = {
  createElement: (tag) => (registry.has(tag) ? Object.assign(new (registry.get(tag))(), { localName: tag }) : { localName: tag }),
  documentElement: { lang: "en" },
  querySelector: () => null,
};
globalThis.setTimeout = () => 0;
console.warn = () => {};

await import(pathToFileURL(path.resolve(cardsDir, "tibber-prices-cards.js")));

const failures = [];
const editorOf = (kind) => registry.get(`tibber-prices-${kind}-card`).getConfigElement();
if (mode === "register") {
  const message = await editorOf("chart").then(
    (editor) => editor.localName,
    (error) => error.message
  );
  if (message !== "boom") failures.push(`another error is hidden: ${message}`);
  const second = await editorOf("chart").then(
    (editor) => editor.localName,
    (error) => error.message
  );
  if (second !== "tibber-prices-chart-card-editor") failures.push(`the failure is remembered: ${second}`);
} else {
  for (const kind of ["forecast", "now", "chart", "energy"]) {
    const editor = await editorOf(kind);
    editor.setConfig?.({});
    if (editor.localName !== "tibber-prices-editor-unavailable") {
      failures.push(`${kind}: ${editor.localName}`);
      continue;
    }
    editor.hass = { language: "en", locale: { language: "en" } };
    const html = editor.shadowRoot.innerHTML;
    if (!html.includes("restart Home Assistant")) failures.push(`${kind}: no advice`);
    if (!html.includes("addedLater")) failures.push(`${kind}: the real message is lost`);
  }
}
if (failures.length) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
