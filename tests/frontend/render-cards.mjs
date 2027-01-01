// Renders every dashboard card against a fake `hass` and a minimal fake DOM, without any
// dependency, and fails on an exception or on "undefined", "null", "NaN" or "Infinity" in what the
// cards write. Run by tests/test_card_rendering.py: node render-cards.mjs <cards directory> <case>
//
// The fake DOM does not parse HTML: every query finds an element, and everything written as markup,
// text or attribute is collected and searched. That checks the texts, not the layout.

import path from "node:path";
import { pathToFileURL } from "node:url";

const [cardsDir, caseName] = process.argv.slice(2);
const NOW = Date.parse("2027-01-13T12:07:00+01:00");
const QUARTER = 15 * 60000;
const HOUR = 4 * QUARTER;

const RealDate = Date;
globalThis.Date = class extends RealDate {
  constructor(...args) {
    super(...(args.length ? args : [NOW]));
  }
  static now() {
    return NOW;
  }
};

const written = [];
const note = (text) => written.push(String(text));
const failures = [];
const frames = [];
const registry = new Map();

class FakeClassList {
  constructor() {
    this.names = new Set();
  }
  add(...names) {
    names.forEach((n) => this.names.add(n));
  }
  remove(...names) {
    names.forEach((n) => this.names.delete(n));
  }
  contains(name) {
    return this.names.has(name);
  }
  toggle(name, force = !this.names.has(name)) {
    if (force) this.names.add(name);
    else this.names.delete(name);
    return force;
  }
}

class FakeElement {
  constructor(tag = "div") {
    this.localName = tag;
    this.tagName = tag.toUpperCase();
    this.nodeName = this.tagName;
    this.classList = new FakeClassList();
    this.attributes = new Map();
    this.dataset = {};
    this.style = { setProperty: (_, v) => note(v), removeProperty() {}, getPropertyValue: () => "" };
    this.childNodes = [];
    this.children = [];
    this.found = new Map();
    this.isConnected = true;
    this.hidden = false;
    this.html = "";
  }
  set innerHTML(value) {
    this.html = String(value);
    this.found.clear();
    note(value);
  }
  get innerHTML() {
    return this.html;
  }
  set textContent(value) {
    note(value);
  }
  get textContent() {
    return "";
  }
  set title(value) {
    note(value);
  }
  set className(value) {
    note(value);
  }
  setAttribute(name, value) {
    note(value);
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  hasAttribute(name) {
    return this.attributes.has(name);
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  toggleAttribute(name, force) {
    if (force) this.attributes.set(name, "");
    else this.attributes.delete(name);
  }
  attachShadow() {
    this.shadowRoot = new FakeElement("shadow-root");
    return this.shadowRoot;
  }
  querySelector(selector) {
    if (!this.found.has(selector)) this.found.set(selector, new FakeElement(selector.match(/^[a-z-]+/)?.[0]));
    return this.found.get(selector);
  }
  querySelectorAll() {
    return [];
  }
  closest() {
    return null;
  }
  contains() {
    return false;
  }
  matches() {
    return false;
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  prepend() {}
  appendChild(node) {
    this.children.push(node);
    return node;
  }
  insertBefore(node) {
    return node;
  }
  replaceWith() {}
  replaceChildren() {}
  remove() {}
  cloneNode() {
    return new FakeElement(this.localName);
  }
  insertAdjacentHTML(_, html) {
    note(html);
  }
  insertAdjacentElement() {}
  addEventListener() {}
  removeEventListener() {}
  dispatchEvent() {
    return true;
  }
  focus() {}
  blur() {}
  click() {}
  scrollTo() {}
  scrollBy() {}
  scrollIntoView() {}
  showModal() {
    this.open = true;
  }
  showPopover() {}
  hidePopover() {}
  close() {
    this.open = false;
  }
  animate() {
    return { finished: Promise.resolve(), cancel() {} };
  }
  getAnimations() {
    return [];
  }
  setPointerCapture() {}
  releasePointerCapture() {}
  getRootNode() {
    return this;
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, right: 460, bottom: 260, width: 460, height: 260, x: 0, y: 0 };
  }
  get clientWidth() {
    return 460;
  }
  get clientHeight() {
    return 260;
  }
  get offsetWidth() {
    return 0;
  }
  get offsetHeight() {
    return 0;
  }
  getComputedTextLength() {
    return 0;
  }
  get offsetLeft() {
    return 0;
  }
  get scrollWidth() {
    return 460;
  }
  get scrollLeft() {
    return 0;
  }
  set scrollLeft(_) {}
  get firstElementChild() {
    return (this.first ??= new FakeElement());
  }
  get lastElementChild() {
    return (this.last ??= new FakeElement());
  }
  get parentElement() {
    return (this.parent ??= new FakeElement());
  }
  get parentNode() {
    return this.parentElement;
  }
  get content() {
    return (this.fragment ??= new FakeElement("fragment"));
  }
}

const listen = { addEventListener() {}, removeEventListener() {} };
globalThis.ShadowRoot = class {};
globalThis.DOMParser = class {};
globalThis.HTMLElement = class extends FakeElement {};
globalThis.customElements = {
  define: (name, cls) => registry.set(name, cls),
  get: (name) => registry.get(name),
  whenDefined: () => Promise.resolve(),
};
globalThis.document = {
  ...listen,
  createElement: (tag) => (registry.has(tag) ? new (registry.get(tag))() : new FakeElement(tag)),
  createElementNS: (_, tag) => new FakeElement(tag),
  querySelector: () => null,
  body: new FakeElement("body"),
  documentElement: Object.assign(new FakeElement("html"), { lang: "en" }),
};
globalThis.window = {
  ...listen,
  customElements: globalThis.customElements,
  dispatchEvent() {},
  matchMedia: () => ({ matches: false, ...listen }),
  innerWidth: 1000,
  innerHeight: 800,
  localStorage: { getItem: () => null, setItem() {} },
};
globalThis.localStorage = globalThis.window.localStorage;
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "", color: "rgb(0, 0, 0)" });
globalThis.requestAnimationFrame = (callback) => frames.push(callback);
globalThis.cancelAnimationFrame = () => {};
globalThis.ResizeObserver = window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
globalThis.setTimeout = (callback) => frames.push(callback);
globalThis.setInterval = () => 0;
globalThis.clearTimeout = globalThis.clearInterval = () => {};

// ---- The data

const midnight = Date.parse("2027-01-13T00:00:00+01:00");
const start = midnight - 96 * QUARTER;
const count = 3 * 96;
const iso = (time) => new RealDate(time).toISOString();
const day = (i) => Math.floor(i / 96); // 0 yesterday, 1 today, 2 tomorrow
const wave = (i) => Math.sin(((i % 96) / 96) * 2 * Math.PI);

const SERIES = {
  normal: { total: (i) => 30 + 10 * wave(i), energy: (i) => 12 + 8 * wave(i) },
  negative: { total: (i) => -5 + 3 * wave(i), energy: (i) => -12 + 8 * wave(i) },
  constant: { total: () => 30, energy: () => 12 },
  zero: { total: () => 0, energy: () => 0 },
  // No price for tomorrow, and none for yesterday
  gaps: {
    total: (i) => 30 + 10 * wave(i),
    energy: (i) => (day(i) === 2 ? null : 12 + 8 * wave(i)),
  },
  // Nothing for today
  today_missing: {
    total: (i) => 30 + 10 * wave(i),
    energy: (i) => (day(i) === 1 ? null : 12),
  },
};

function makeHass(series) {
  const levelAt = () => "cheap";
  const list = (value) => Array.from({ length: count }, (_, i) => value(i));
  const prices = list(series.total);
  const block = (from, to, extra = {}) => {
    const values = prices.slice((from - start) / QUARTER, (to - start) / QUARTER).filter((v) => v !== null);
    const sorted = [...values].sort((a, b) => a - b);
    const mean = values.reduce((a, b) => a + b, 0) / values.length;
    return {
      start: iso(from),
      end: iso(to),
      price_mean: mean,
      price_median: sorted[sorted.length >> 1],
      price_min: sorted[0],
      price_max: sorted[sorted.length - 1],
      price_min_at: iso(from + values.indexOf(sorted[0]) * QUARTER),
      price_max_at: iso(from + values.indexOf(sorted[sorted.length - 1]) * QUARTER),
      level: levelAt(Math.round((from - start) / QUARTER)),
      volatility: "low",
      ...extra,
    };
  };
  const daily = (i) => {
    const entry = block(start + i * 96 * QUARTER, start + (i + 1) * 96 * QUARTER);
    return { ...entry, date: `2027-01-${12 + i}`, reference: "mean", price_reference: entry.price_mean };
  };
  const hours = [];
  for (let at = midnight + 11 * HOUR; at < midnight + 48 * HOUR; at += HOUR) hours.push(block(at, at + HOUR));
  const parts = ["morning", "day", "evening", "night"].map((part, i) =>
    block(midnight + (6 + 6 * i) * HOUR, midnight + (12 + 6 * i) * HOUR, { part, complete: true })
  );
  const spans = [
    [NOW - HOUR, NOW + HOUR],
    [midnight + 42 * HOUR, midnight + 44 * HOUR],
  ].map(([a, b]) => ({ start: iso(a), end: iso(b) }));
  const entities = {};
  const states = {};
  const add = (key, id, state, attributes) => {
    entities[id] = { entity_id: id, platform: "tibber_prices", device_id: "home", translation_key: key };
    states[id] = { entity_id: id, state, attributes };
  };
  add("current_interval_price", "sensor.price", String(prices[96 + 48]), {
    unit_of_measurement: "ct/kWh",
    home_time_zone: "Europe/Berlin",
    outlook_units: { display: "subunit", base: "€/kWh", subunit: "ct/kWh" },
    outlook_hours: hours,
    outlook_day_parts: parts,
    outlook_days: [daily(1), daily(2)],
    outlook_yesterday: daily(0),
    outlook_day_part_hours: {},
    outlook_past_periods: {},
    outlook_quarters: {
      start: iso(start),
      minutes: 15,
      prices,
      energy: list(series.energy),
      levels: list(levelAt),
    },
  });
  add("best_price_period", "binary_sensor.best", "on", { periods: spans });
  add("peak_price_period", "binary_sensor.peak", "off", { periods: [] });
  add("tomorrow_data_available", "binary_sensor.tomorrow", "on", {});
  add("current_price_trend", "sensor.trend", "rising", { icon: "mdi:trending-up" });
  return {
    language: "en",
    locale: { language: "en" },
    config: { time_zone: "Europe/Berlin" },
    themes: {},
    entities,
    states,
    devices: { home: { name: "Home" } },
    callWS: () => new Promise(() => {}),
    connection: {
      subscribeMessage: () => Promise.resolve(() => {}),
      sendMessagePromise: () => new Promise(() => {}),
      ...listen,
    },
  };
}

// ---- The run

const CARDS = [
  ["tibber-prices-chart-card", {}],
  ["tibber-prices-chart-card", { views: ["tomorrow"] }],
  ["tibber-prices-chart-card", { header: "dial" }],
  ["tibber-prices-forecast-card", {}],
  ["tibber-prices-now-card", {}],
  ["tibber-prices-now-card", { style: "gauge" }],
  ["tibber-prices-now-card", { style: "clock" }],
  ["tibber-prices-energy-card", {}],
];

const flush = () => {
  for (let round = 0; frames.length && round < 20; round += 1) frames.splice(0).forEach((callback) => callback());
  frames.length = 0;
};

function attempt(label, run) {
  try {
    run();
    flush();
  } catch (error) {
    failures.push(`${label}: ${error.stack.split("\n").slice(0, 4).join(" | ")}`);
  }
}

// Every detail a tap can open, and every slot the chart's cursor can rest on
function explore(label, element) {
  for (const i of (element._details || []).keys()) {
    attempt(`${label}, details ${i}`, () => element._openDetails(i, new FakeElement()));
  }
  for (const i of (element._dayDetails || []).keys()) {
    attempt(`${label}, day ${i}`, () => element._openDayDetails(i, new FakeElement()));
  }
  const slots = element._geo?.slots || [];
  for (let i = 0; i < slots.length; i += 7) {
    attempt(`${label}, cursor ${i}`, () => {
      element._cursor = i;
      element._drawCursor();
    });
  }
}

function search(label) {
  for (const text of written.splice(0)) {
    const visible = text.replace(/<style[\s\S]*?<\/style>/g, "");
    const found = visible.match(/.{0,60}(?<![\w-])(undefined|null|NaN|Infinity)(?![\w-]).{0,40}/);
    if (found) failures.push(`${label}: "${found[1]}" in …${found[0]}…`);
  }
}

await import(pathToFileURL(path.resolve(cardsDir, "tibber-prices-cards.js")));
flush();
written.length = 0;

const hass = makeHass(SERIES[caseName]);
for (const source of ["total", "energy"]) {
  for (const [tag, options] of CARDS) {
    const label = `${tag} ${JSON.stringify(options)} ${source}`;
    attempt(label, () => {
      const element = new (registry.get(tag))();
      element.setConfig({ device_id: "home", price_source: source, ...options });
      element.hass = hass;
      flush();
      explore(label, element);
    });
    search(label);
  }
  const label = `tile feature ${source}`;
  attempt(label, () => {
    const feature = new (registry.get("tibber-prices-outlook-feature"))();
    feature.setConfig({ price_source: source });
    feature.hass = hass;
    feature.stateObj = hass.states["sensor.price"];
  });
  search(label);
}

// The energy card says where the Energy dashboard has nothing it adds, and shows made-up curves in
// the card picker only
const energy = async ({ sources, fail, picker, preview, admin = true }) => {
  const hass = makeHass(SERIES[caseName]);
  hass.user = { is_admin: admin };
  hass.callWS = ({ type }) => {
    if (type !== "energy/get_prefs") return Promise.resolve({});
    return fail ? Promise.reject({ code: fail }) : Promise.resolve({ energy_sources: sources || [] });
  };
  // Each run asks anew: the answer is shared by time zone for a while
  hass.states["sensor.price"].attributes.home_time_zone = energy.zones.shift();
  const element = new (registry.get("tibber-prices-energy-card"))();
  element.setConfig({ device_id: "home" });
  if (picker) element.parent = { localName: "hui-card-picker" };
  if (preview) element.preview = true;
  element.hass = hass;
  for (let round = 0; round < 5; round += 1) {
    flush();
    await new Promise((resolve) => setImmediate(resolve));
  }
  const note = element.shadowRoot.querySelector(".energy-note");
  return { note: note.hidden ? "" : note.innerHTML, element };
};
energy.zones = ["Europe/Stockholm", "Europe/Paris", "Europe/Madrid", "Europe/Rome", "Europe/Vienna", "Europe/Prague"];
if (caseName === "normal") {
  try {
    const none = await energy({ sources: [] });
    expect("says what is missing, with the way there", none.note.includes("no solar panels") && none.note.includes('href="/config/energy"'));
    expect("no setup at all counts too", (await energy({ fail: "not_found" })).note.includes("no solar panels"));
    expect("a failed request says nothing", (await energy({ fail: "timeout" })).note === "");
    expect("nothing to say with a battery", (await energy({ sources: [{ type: "battery" }] })).note === "");
    // (The picker hands the card its config and `hass`, and never sets `preview`)
    const picked = await energy({ sources: [], picker: true });
    picked.element.connectedCallback();
    expect("a preview in the picker is marked", picked.element.getAttribute("data-in-picker") !== null);
    expect("the picker shows an example and says so", picked.note.includes("Example") && picked.element._availableSeries().includes("charge"));
    expect("beside the editor the home's own data", !(await energy({ sources: [], preview: true })).note.includes("Example"));
  } catch (error) {
    failures.push(`energy card sources: ${error.stack}`);
  }
  search("energy card sources");
}

// Home Assistant sets the page's language after this module has loaded, and the picker reads the
// names when it opens
if (caseName === "normal") {
  document.documentElement.lang = "de";
  const card = window.customCards.find((each) => each.type === "tibber-prices-energy-card");
  expect("the picker reads the card's name in the page's language", card.name === "Tibber-Preise mit Solar & Batterie");
  expect("and its description", card.description.startsWith("Das Preisdiagramm"));
  expect("and the feature's name", window.customCardFeatures[0].name === "Preisvorschau");
  document.documentElement.lang = "en";
  written.length = 0;
}

function expect(label, holds) {
  if (!holds) failures.push(`${label}: not as expected`);
}

// What a forecast card writes, and then the details of the hour or part of the day starting at `at`
function forecast(hass, kind, at) {
  const element = new (registry.get("tibber-prices-forecast-card"))();
  element.setConfig({ device_id: "home" });
  written.length = 0;
  element.hass = hass;
  flush();
  const card = written.splice(0);
  element._openDetails(element._detailIndex.get(`${kind}|${at}`), new FakeElement());
  flush();
  return { card, details: written.splice(0) };
}

// What a forecast detail advises: whether waiting pays, and from when
function advice(language, kind, prices, tapped) {
  const hass = makeHass(SERIES.normal);
  hass.language = hass.locale.language = language;
  const { attributes } = hass.states["sensor.price"];
  const key = kind === "hours" ? "outlook_hours" : "outlook_day_parts";
  const at = (hour) => midnight + hour * HOUR;
  const list = attributes[key];
  // The parts reach one further than the data above, to the next morning
  if (kind === "parts") list.push({ ...list[0], start: iso(at(30)), end: iso(at(36)) });
  attributes[key] = list.map((block) => ({ ...block, price_mean: prices[(Date.parse(block.start) - midnight) / HOUR] ?? 25 }));
  const { details } = forecast(hass, kind, at(tapped));
  const sentences = /(?:Waiting pays|Warten lohnt sich|Nothing cheaper|No later)[^<]*?\.(?= |<|$)/g;
  return [...new Set(details.flatMap((text) => text.match(sentences) || []))].join(" ");
}

if (caseName === "normal") {
  const night = (...values) => Object.fromEntries(values.map((value, i) => [24 + i, value]));
  const later = (when, percent) => `Waiting pays: ${when}, it's ${percent} cheaper.`;
  const soon = (when, percent, best, bestPercent) =>
    `Waiting pays: ${when}, it's already ${percent} cheaper, and cheapest ${best} (${bestPercent}).`;
  for (const [name, expected, ...of] of [
    ["an earlier hour brings most of it", soon("Thursday from 00:00", "20%", "from 03:00", "24%"), "en", "hours", night(19.5, 19.7, 19.6, 18.65), 12],
    ["on the same day", soon("today from 15:00", "20%", "from 17:00", "24%"), "en", "hours", { 15: 19.5, 16: 19.5, 17: 18.65 }, 12],
    ["a short dip", later("Thursday from 03:00", "24%"), "en", "hours", night(19.5, 24, 24, 18.65), 12],
    ["exactly 80 %", soon("Thursday from 00:00", "16%", "from 01:00", "20%"), "en", "hours", { 12: 25.3, ...night(21.3, 20.3) }, 12],
    ["just below 80 %", later("Thursday from 01:00", "20%"), "en", "hours", night(21.1, 20), 12],
    ["equal percentages", later("Thursday from 00:00", "24%"), "en", "hours", night(18.7, 18.65), 12],
    ["the first part that fits", soon("this evening", "20%", "Thursday morning", "24%"), "en", "parts", { 18: 19.5, 24: 24, 30: 18.65 }, 12],
    ["a later part that fits", soon("Thursday night", "20%", "Thursday morning", "24%"), "en", "parts", { 18: 24, 24: 19.5, 30: 18.65 }, 12],
    ["down to a price below zero", later("today from 15:00", "23 ct"), "en", "hours", { 12: 20, 15: -3 }, 12],
    ["a percentage that says nothing", later("today from 15:00", "21 ct"), "en", "hours", { 12: 1, 15: -20 }, 12],
    ["German", "Warten lohnt sich: Schon Donnerstag ab 00:00 ist es 20 % günstiger, am günstigsten ab 03:00 (24 %).", "de", "hours", night(19.5, 19.7, 19.6, 18.65), 12],
  ]) {
    attempt(`advice, ${name}`, () => {
      const said = advice(...of).replace(/\u00a0/g, " ");
      expect(`advice, ${name}: ${said}`, said === expected.replace(/\u00a0/g, " "));
    });
  }
  // Nothing cheaper later, as with one price around the clock: no advice to wait
  for (const kind of ["hours", "parts"]) {
    attempt(`advice, nothing cheaper (${kind})`, () => {
      const said = advice("en", kind, {}, 12);
      expect(`advice, nothing cheaper: ${said}`, !said.includes("Waiting pays"));
    });
  }
}

if (caseName === "normal") {
  const { fixedPriceFormat, isStepInPrice, shownChange, stepInPrice } = await import(pathToFileURL(path.join(cardsDir, "util.js")));
  const hass = makeHass(SERIES.normal);
  const format = fixedPriceFormat(hass, 0);
  expect("no minus on a price rounded to zero", format(-0.3) === "0" && format(-3) === "-3");
  expect("a step up from below zero", stepInPrice(hass, -2, 1, "ct/kWh") === "+3 ct");
  expect("a step down to below zero", stepInPrice({ ...hass, locale: { number_format: "decimal_comma" } }, 0.3, -0.1, "€/kWh") === "\u22120,40 €");
  expect("a change from zero has a direction", shownChange(-3, 0, format) < 0 && shownChange(0.2, 0, format) === 0);
  expect("a percentage up to 1000 %", !isStepInPrice(1, 10.9) && isStepInPrice(1, 11));
  expect("and only between prices above zero, or down to it", isStepInPrice(0, 1) && isStepInPrice(1, -1) && !isStepInPrice(1, 0));
}

// The time never two bare digits beside a price of two digits; in the details it is the axis below
if (caseName === "normal") {
  attempt("the hour now keeps its time where only every other bar has one", () => {
    const hass = makeHass(SERIES.normal);
    const part = hass.states["sensor.price"].attributes.outlook_day_parts[1];
    for (const first of [11, 12]) {
      Object.assign(part, { start: iso(midnight + first * HOUR), end: iso(midnight + (first + 8) * HOUR) });
      const { details } = forecast(hass, "parts", midnight + first * HOUR);
      const columns = details.join("").split('<div class="zcol').slice(1);
      const labelled = columns.map((column) => !column.slice(0, column.indexOf('"')).includes("is-between"));
      const now = columns.findIndex((column) => column.startsWith(" current"));
      expect(`from ${first}:00, eight hours marked as long`, details.join("").includes('class="zoom is-long'));
      expect(`from ${first}:00, every other one from now`, now === 12 - first && labelled.every((has, i) => has === ((i - now) % 2 === 0)));
    }
  });
  attempt("times and prices", () => {
    for (const [kind, at, time] of [
      ["hours", midnight + 13 * HOUR, "13:15"],
      ["parts", midnight + 12 * HOUR, "13:00"],
    ]) {
      const { card, details } = forecast(makeHass(SERIES.normal), kind, at);
      expect("the hour strip names an hour 13:00", /class="name"[^>]*>13:00</.test(card.join("")));
      const columns = details.join("").split('<div class="zcol').slice(1);
      expect(`${kind}: ${time} in the details`, columns.some((column) => column.includes(`class="zlabel">${time}<`)));
      expect(
        `${kind}: price, bar, time from top to bottom`,
        columns.every((column) => {
          const [label, graph, value] = ["zlabel", "zgraph", "zvalue"].map((name) => column.indexOf(`class="${name}"`));
          return value >= 0 && value < graph && graph < label;
        })
      );
    }
  });
}

if (failures.length) {
  console.error([...new Set(failures)].slice(0, 40).join("\n"));
  process.exit(1);
}
process.exit(0);
