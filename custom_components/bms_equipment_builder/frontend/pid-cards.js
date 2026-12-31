/* P&ID cards of generated dashboards (read only: they never call a service).
 *
 * bms-pid-switch-card      one drawing at a time out of several, with a selector; the choice is
 *                          kept in the browser, per machine.
 * bms-ahu-isometric-card   cutaway drawing of an air handling unit with live values.
 *
 * Every live look needs proof: air and wheel move only with the fan proof on, and a value that
 * is missing shows as a dash, never as zero.
 */
import { ART, LOUVER } from "./ahu-isometric-art.js";

const MISSING = ["unknown", "unavailable", ""];
const READ_ONLY = /^(sensor|binary_sensor)\./;

// ---- drawing selector ------------------------------------------------------------------------

const SWITCH_CSS = `
:host{display:block}
.wrap{position:relative}
.bar{display:flex;justify-content:flex-end;margin:0 0 8px}
.seg{display:inline-flex;background:#0b131b;border:1px solid #243445;border-radius:10px;padding:3px;gap:3px}
button{font:600 13px Roboto,"Segoe UI",sans-serif;color:#9fb0c0;background:none;border:0;border-radius:7px;padding:7px 14px;min-height:34px;cursor:pointer}
button[aria-selected=true]{background:#1d3a4d;color:#e8eef4}
button:focus-visible{outline:2px solid #38bdf8;outline-offset:1px}
[hidden]{display:none!important}`;

class BmsPidSwitchCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._cards = [];
    this._index = 0;
  }

  setConfig(config) {
    if (!config || !Array.isArray(config.cards) || !config.cards.length)
      throw new Error("bms-pid-switch-card needs a list of cards");
    this._config = config;
    this._cards = [];
    this._index = this._initial();
    this._build();
  }

  set hass(hass) {
    this._hass = hass;
    const card = this._cards[this._index];
    if (card) card.hass = hass; // hidden drawings are updated when they are shown
  }

  getCardSize() {
    return 12;
  }

  get _key() {
    return "bms-pid-view:" + (this._config.machine || location.pathname);
  }

  /** Position of a drawing by its key ("pid", "isometric"), or -1. */
  _position(key) {
    return key ? (this._config.keys || []).indexOf(key) : -1;
  }

  /** ?pid=isometric in the address (wall displays), then this browser's last choice. */
  _initial() {
    let stored = null;
    try {
      stored = localStorage.getItem(this._key);
    } catch (_e) {
      /* storage blocked: the default is used */
    }
    const asked = new URLSearchParams(location.search).get("pid");
    for (const key of [asked, stored, this._config.default]) {
      const i = this._position(key);
      if (i >= 0 && i < this._config.cards.length) return i;
    }
    return 0;
  }

  _build() {
    const root = this.shadowRoot;
    root.replaceChildren();
    const style = document.createElement("style");
    style.textContent = SWITCH_CSS;
    const bar = document.createElement("div");
    bar.className = "bar";
    const seg = document.createElement("div");
    seg.className = "seg";
    seg.setAttribute("role", "tablist");
    this._buttons = this._config.cards.map((_c, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("role", "tab");
      b.textContent = (this._config.labels || [])[i] || "Drawing " + (i + 1);
      b.addEventListener("click", () => this._choose(i));
      b.addEventListener("keydown", (ev) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[ev.key];
        if (!step) return;
        const next = (i + step + this._buttons.length) % this._buttons.length;
        this._choose(next);
        this._buttons[next].focus();
      });
      seg.append(b);
      return b;
    });
    bar.append(seg);
    bar.hidden = this._config.cards.length < 2;
    this._slots = this._config.cards.map(() => {
      const d = document.createElement("div");
      d.setAttribute("role", "tabpanel");
      return d;
    });
    root.append(style, bar, ...this._slots);
    this._show();
  }

  _choose(i) {
    this._index = i;
    try {
      const key = (this._config.keys || [])[i];
      if (key) localStorage.setItem(this._key, key);
    } catch (_e) {
      /* not remembered */
    }
    this._show();
  }

  async _show() {
    const i = this._index;
    this._buttons.forEach((b, n) => {
      b.setAttribute("aria-selected", String(n === i));
      b.tabIndex = n === i ? 0 : -1;
    });
    this._slots.forEach((s, n) => (s.hidden = n !== i));
    if (!this._cards[i]) await this._create(i);
    else if (this._hass) this._cards[i].hass = this._hass;
  }

  /** A drawing is created the first time it is shown. */
  async _create(i) {
    const config = this._config;
    const helpers = await window.loadCardHelpers();
    if (config !== this._config || this._cards[i]) return; // replaced while loading
    const card = helpers.createCardElement(config.cards[i]);
    card.addEventListener(
      "ll-rebuild",
      (ev) => {
        ev.stopPropagation();
        if (config !== this._config) return;
        this._cards[i] = undefined;
        this._create(i);
      },
      { once: true }
    );
    if (this._hass) card.hass = this._hass;
    this._cards[i] = card;
    this._slots[i].replaceChildren(card);
  }
}

// ---- isometric air handling unit -------------------------------------------------------------

const AHU_CSS = `
:host{display:block}
ha-card{display:block;background:#0d151d;border:1px solid #1d2a37;border-radius:16px;overflow:hidden;color:#e8eef4;box-shadow:none;font:14px/1.4 Roboto,"Segoe UI",sans-serif;container-type:inline-size}
.head{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 16px}
.name{font-size:20px;font-weight:700;margin-right:auto}
.pill,.chip{border:1px solid #41596a;border-radius:99px;padding:4px 12px;font-size:13px;font-weight:700;color:#b0c3cc;background:#14222c}
.pill.ok{color:#34d399;border-color:#2c7869}
.pill.warn,.chip.warn{color:#fbbf24;border-color:#8c663e}
.pill.bad,.chip.bad{color:#fecaca;border-color:#b94a4a;background:#4a1d20}
[hidden]{display:none!important}
svg{display:block;width:100%;height:auto;max-height:max(320px,calc(100vh - 215px));background:linear-gradient(#0d2737,#071821)}
.offline svg{opacity:.55}
.note{font-size:14px;font-weight:600;fill:#abc0cc;letter-spacing:.04em}
.reading{font-size:27px;font-weight:750;fill:#f2f8fb;font-variant-numeric:tabular-nums}
.minor{font-size:14px;fill:#9db1bc}
.minor.warn{fill:#fbbf24;font-weight:700}
.reading.run{fill:#34d399}.reading.fault{fill:#f87171}.reading.wait{fill:#fbbf24}
.callout{fill:#102b3a;stroke:#456475;stroke-width:1.2}
.badge{fill:#123b35;stroke:#34d399;stroke-width:1.5}.badgetext{font-size:15px;font-weight:700;fill:#6ee7b7}
.leader{fill:none;stroke:#83acbe;stroke-width:1.2;stroke-dasharray:3 4}
[data-entity]{cursor:pointer}[data-entity]:focus-visible{outline:2px solid #38bdf8}
.air{stroke:#6bddff;stroke-width:4;stroke-linecap:round;stroke-dasharray:12 14;fill:none;opacity:0;transition:opacity .25s}
.air.active{opacity:.85;animation:flow 1.1s linear infinite}
.air[data-air=ra]{stroke:#a5c9ff}.air[data-air=main]{stroke:#80e5e9}.air[data-air=oa]{stroke:#78e5ff}
@keyframes flow{to{stroke-dashoffset:-52}}
#wheel{transform-box:fill-box;transform-origin:50% 50%}
#wheel.active{animation:spin 1.1s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
[data-coil]{transition:filter .4s}
[data-coil=heat].active{filter:drop-shadow(0 0 8px #f08b4c)}
[data-coil=cool].active{filter:drop-shadow(0 0 8px #5dc7ff)}
.values{display:none;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;padding:10px}
.values.extra{display:grid}
.cell{background:#0b131b;border:1px solid #243445;border-radius:10px;padding:8px 11px;min-width:0}
.cell .l{color:#8ea0b1;font-size:12px;font-weight:600}
.cell .v{font-size:20px;font-weight:750;font-variant-numeric:tabular-nums}
.cell .s{color:#8ea0b1;font-size:12px}.cell .s.warn{color:#fbbf24;font-weight:700}
.foot{padding:0 16px 10px;color:#7d8fa1;font-size:11px}
@container (max-width:719px){
.labels{display:none}
.values{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
svg{max-height:none}
.head{padding:10px}}
@media(prefers-reduced-motion:reduce){.air.active,#wheel.active{animation:none}[data-coil]{transition:none}}`;

const SVG = "http://www.w3.org/2000/svg";

/* Value boxes: key, label, box (x, y, width), accent colour, leader line, kind. A box exists only
 * when its point is mapped. "sub" is a second value in the same box. */
const BOXES = [
  { key: "outdoor", label: "OUTSIDE AIR", x: 24, y: 387, w: 157, color: "#65c7e6", kind: "temp", leader: "M102.5 448V456L99.5 482" },
  { key: "post", label: "AFTER PREHEAT", x: 195, y: 387, w: 165, color: "#e4a063", kind: "temp", leader: "M274.5 448V456L333.4 480" },
  { key: "mixed", label: "MIXED AIR", x: 605, y: 392, w: 168, color: "#83d5c6", kind: "temp", leader: "M605 453V452L485.6 454" },
  { key: "ra", label: "RETURN DAMPER", x: 601, y: 325, w: 215, color: "#a5c9ff", kind: "percent", leader: "M601 355H579" },
  { key: "supply", label: "SUPPLY AIR", x: 1090, y: 392, w: 250, color: "#8dd9e9", kind: "temp", sub: "sp", subLabel: "SP", leader: "M1212.5 453V459L1155.4 461" },
  { key: "ret", label: "RETURN AIR", x: 1030, y: 12, w: 171, color: "#a5c9ff", kind: "temp", leader: "M1115.5 73V81L1146.6 104" },
  { key: "oa", label: "OUTDOOR DAMPER", x: 44, y: 815, w: 215, color: "#65c7e6", kind: "percent" },
  { key: "heat", label: "HEATING VALVE", x: 271, y: 815, w: 200, color: "#e4a063", kind: "percent" },
  { key: "filter", label: "FILTER DP", x: 483, y: 815, w: 163, color: "#708c9a", kind: "number" },
  { key: "cool", label: "COOLING VALVE", x: 658, y: 815, w: 200, color: "#76b9e6", kind: "percent" },
  { key: "fan", label: "SUPPLY FAN", x: 870, y: 815, w: 320, color: "#b3cbd5", kind: "fan" },
  { key: "static", label: "DUCT STATIC", x: 1202, y: 815, w: 210, color: "#708c9a", kind: "number", sub: "staticSp", subLabel: "SP" },
];
const HEAT_IN_MAIN_CASING = "translate(395 -84) scale(1 1.149)";

function svgEl(tag, attrs = {}, text) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
}

function htmlEl(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}

const project = (x, y, z) => [(x + 0.64 * z).toFixed(2), (y - 0.44 * z).toFixed(2)];

function signedArea(v) {
  let a = 0;
  for (let i = 0; i < v.length; i++) {
    const p = v[i];
    const q = v[(i + 1) % v.length];
    a += Number(p[0]) * Number(q[1]) - Number(q[0]) * Number(p[1]);
  }
  return a / 2;
}

/** Faces of one damper blade opened pct %, in drawing coordinates. */
export function louver(kind, x, y, half, depth, pct) {
  const theta = (Math.PI * 0.5 * pct) / 100;
  const cs = Math.cos(theta);
  const sn = Math.sin(theta);
  const [ux, uy, vx, vy] = kind === "oa" ? [sn, cs, cs, -sn] : [cs, sn, -sn, cs];
  const h = half;
  const t = Math.min(2.7, h * 0.23);
  const profile = [
    [-h, 0], [-h * 0.74, -t * 0.78], [-h * 0.25, -t], [h * 0.56, -t * 0.52],
    [h, 0], [h * 0.56, t * 0.52], [-h * 0.25, t], [-h * 0.74, t * 0.78],
  ];
  const at = (a, z) => project(x + ux * a[0] + vx * a[1], y + uy * a[0] + vy * a[1], z);
  const near = profile.map((a) => at(a, 5));
  const far = profile.map((a) => at(a, depth - 5));
  const join = (v) => v.map((p) => p.join(",")).join(" ");
  return {
    faces: profile.map((_, i) => {
      const j = (i + 1) % profile.length;
      const v = [near[i], near[j], far[j], far[i]];
      const area = signedArea(v);
      return { points: join(v), visible: kind === "oa" ? area > 0.005 : area < -0.005 };
    }),
    nose: join(near),
    ridge: "M" + near[2].join(" ") + "L" + far[2].join(" "),
    seal: "M" + near[4].join(" ") + "L" + far[4].join(" "),
  };
}

/** Everything the drawing shows, computed from Home Assistant states (no DOM). */
export function ahuModel(config, states) {
  const ents = config.entities || {};
  const raw = (id) => {
    const v = id && states[id] ? states[id].state : undefined;
    return typeof v === "string" && !MISSING.includes(v) ? v : null;
  };
  const flag = (id) => ({ on: true, off: false })[raw(id)] ?? null;
  const unit = (id) => states[id]?.attributes?.unit_of_measurement || "";
  const offline = flag(ents.offline) === true;
  const num = (id) => {
    const s = offline ? null : raw(id);
    const v = s === null ? NaN : Number(s);
    return Number.isFinite(v) ? v : null;
  };
  const modeOf = (key) => {
    const id = (config.modes || {})[key];
    return id ? { id, value: offline ? null : raw(id) } : null;
  };
  const temp = (id) => {
    const v = num(id);
    // A shorted or open thermistor reads at the end of its range: not a temperature.
    const [low, high] = unit(id).includes("C") ? [-39.5, 120] : [-39, 250];
    return v !== null && v > low && v < high ? v : null;
  };
  // While an output is not in Auto the drawing shows the output, not the program's value.
  const percent = (key) => {
    const mode = modeOf(key);
    let v = num(ents[key]);
    if (mode) {
      if (mode.value === null) return null;
      if (mode.value === "off") return 0;
      if (mode.value === "manual" || mode.value === "hand") {
        const given = states[mode.id].attributes?.value;
        v = given === null || given === undefined || given === "" ? NaN : Number(given);
      }
    }
    return v !== null && Number.isFinite(v) && v >= 0 && v <= 100 ? v : null;
  };
  const show = (v, u, d = 1) => (v === null ? "—" : v.toFixed(d) + (u ? " " + u : ""));

  const proof = offline ? null : flag(ents.proof);
  const command = offline ? null : flag(ents.command);
  const alarms = (config.alarms || []).map((a) => ({ label: a.label, on: flag(a.entity) }));
  const active = offline ? [] : alarms.filter((a) => a.on === true).map((a) => a.label);
  const out = { offline, proof, active, values: {}, percent: {}, missing: [] };

  for (const box of BOXES) {
    const id = ents[box.key];
    if (box.kind === "fan" || !id) continue;
    let text;
    if (box.kind === "temp") text = show(temp(id), unit(id));
    else if (box.kind === "percent") {
      out.percent[box.key] = percent(box.key);
      text = show(out.percent[box.key], "%", 0);
    } else text = show(num(id), unit(id), 2);
    if (text === "—") out.missing.push(box.label.toLowerCase());
    const mode = modeOf(box.key);
    const value = { text, note: "", warn: false };
    if (mode) {
      value.note = mode.value === null ? "MODE ?" : mode.value.toUpperCase();
      value.warn = mode.value !== "auto";
    } else if (box.sub && ents[box.sub]) {
      const sp = ents[box.sub];
      value.note =
        box.subLabel + " " + (box.kind === "temp" ? show(temp(sp), unit(sp)) : show(num(sp), unit(sp), 2));
    }
    out.values[box.key] = value;
  }

  const mode = modeOf("fan");
  const forced = mode && mode.value !== null && mode.value !== "auto";
  const details = [];
  if (forced) details.push(mode.value.toUpperCase());
  if (mode && mode.value === null) details.push("MODE ?");
  if (ents.amps) details.push(show(num(ents.amps), "A"));
  if (ents.speed) details.push(show(num(ents.speed), unit(ents.speed)));
  const fan =
    proof === true ? ["RUNNING", "run"]
    : proof === null ? ["NO PROOF DATA", "wait"]
    : command === true ? ["NOT PROVEN", "wait"]
    : ["STOPPED", ""];
  out.values.fan = { text: fan[0], look: fan[1], note: details.join(" · "), warn: Boolean(mode) && mode.value !== "auto" };
  if (proof === null && ents.proof) out.missing.push("fan proof");

  // One status for the machine: its own status entity when it has one, never a second opinion.
  const status = offline ? null : raw(ents.status);
  const level = states[ents.status]?.attributes?.level;
  if (offline) out.status = ["CONTROLLER OFFLINE", "bad"];
  else if (status) {
    const known = { ok: "ok", warn: "warn", bad: "bad" }[level];
    out.status = [status, active.length ? "bad" : known || (level === undefined && proof ? "ok" : "")];
  } else if (active.length) out.status = ["ALARM", "bad"];
  else out.status = [fan[0], { run: "ok", wait: "warn" }[fan[1]] || ""];

  out.override = !offline && flag(ents.override) === true;
  out.manual = Object.keys(config.modes || {}).filter((k) => {
    const v = modeOf(k)?.value;
    return v !== null && v !== undefined && v !== "auto";
  });
  out.economizer = !offline && flag(ents.economizer) === true && command !== false && proof !== false;
  out.flow = {
    main: proof === true,
    oa: proof === true && (out.percent.oa ?? 0) > 2,
    ra: proof === true && (out.percent.ra ?? 0) > 2,
  };
  if (offline) out.missing = [];
  return out;
}

class BmsAhuIsometricCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  setConfig(config) {
    if (!config || typeof config.entities !== "object" || !config.entities)
      throw new Error("bms-ahu-isometric-card needs entities");
    this._config = config;
    this._drawn = {};
    this._build();
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._update();
  }

  getCardSize() {
    return 12;
  }

  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 6 };
  }

  _build() {
    const c = this._config;
    const root = this.shadowRoot;
    root.replaceChildren();
    const style = htmlEl("style", "", AHU_CSS);
    const card = document.createElement("ha-card");
    this._card = card;
    const head = htmlEl("div", "head");
    this._status = htmlEl("span", "pill");
    this._chips = htmlEl("span");
    this._chips.style.display = "contents";
    head.append(htmlEl("span", "name", c.title || ""), this._chips, this._status);

    const svg = svgEl("svg", { viewBox: "0 0 1440 895", role: "img", "aria-label": (c.title || "Air handling unit") + ", isometric schematic, not to scale" });
    svg.innerHTML = ART; // constant artwork, no configuration or state in it
    this._svg = svg;
    for (const g of svg.querySelectorAll("[data-louver]")) g.innerHTML = LOUVER;
    this._shape(svg);

    const labels = svgEl("g", { class: "labels" });
    const values = htmlEl("div", "values");
    this._nodes = {};
    for (const box of BOXES) {
      const entity = c.entities[box.key === "fan" ? "proof" : box.key];
      if (!entity) continue;
      this._nodes[box.key] = [this._callout(labels, box, entity), this._cell(values, box.label, entity)];
    }
    if (c.entities.economizer) {
      this._econ = svgEl("g");
      this._econ.append(
        svgEl("rect", { x: 828, y: 340, width: 210, height: 34, rx: 17, class: "badge" }),
        svgEl("text", { x: 933, y: 362, "text-anchor": "middle", class: "badgetext" }, "ECONOMIZER ACTIVE")
      );
      labels.append(this._econ);
    }
    svg.append(labels);

    // Mapped points with no place on this drawing are listed, never dropped.
    const extra = htmlEl("div", "values extra");
    this._extra = (c.extra || []).map((e) => [e.entity, this._cell(extra, e.label, e.entity)]);
    extra.hidden = !this._extra.length;

    card.append(head, svg, values, extra, htmlEl("div", "foot", "Schematic, not to scale. Damper blades follow the mapped signal, which may be a command."));
    root.append(style, card);
  }

  /** Keep only the parts this unit has, and put the heating coil where the unit has it. */
  _shape(svg) {
    const c = this._config;
    const part = (sel) => svg.querySelector(sel);
    const heat = part("[data-coil=heat]");
    const cool = part("[data-coil=cool]");
    if (c.heating === "main") {
      heat.setAttribute("transform", HEAT_IN_MAIN_CASING);
      cool.before(heat);
    } else if (c.heating !== "preheat") heat.remove();
    if (!c.cooling) {
      cool.remove();
      part("[data-part=pan]").remove();
    }
    for (const key of ["outdoor", "post", "mixed", "supply", "ret"])
      if (!c.entities[key]) part("[data-part=sensor-" + key + "]").remove();
  }

  _callout(parent, box, entity) {
    const g = svgEl("g");
    if (box.leader) g.append(svgEl("path", { d: box.leader, class: "leader" }));
    const text = svgEl("text", { x: box.x + 12, y: box.y + 47, class: "reading" }, "—");
    const note = svgEl("text", { x: box.x + box.w - 10, y: box.y + 45, class: "minor", "text-anchor": "end" });
    g.append(
      svgEl("rect", { x: box.x, y: box.y, width: box.w, height: 61, rx: 9, class: "callout" }),
      svgEl("rect", { x: box.x + 1, y: box.y + 8, width: 3, height: 45, rx: 1.5, fill: box.color }),
      svgEl("text", { x: box.x + 12, y: box.y + 21, class: "note" }, box.label),
      text,
      note
    );
    this._moreInfo(g, entity, box.label);
    parent.append(g);
    return { text, note, base: "reading", noteBase: "minor" };
  }

  _cell(parent, label, entity) {
    const cell = htmlEl("div", "cell");
    const text = htmlEl("div", "v", "—");
    const note = htmlEl("div", "s");
    cell.append(htmlEl("div", "l", label), text, note);
    this._moreInfo(cell, entity, label);
    parent.append(cell);
    return { text, note, base: "v", noteBase: "s" };
  }

  /** Details open for sensors only, like the rest of the generated drawings. */
  _moreInfo(el, entity, label) {
    if (!READ_ONLY.test(entity)) return;
    el.dataset.entity = entity;
    el.setAttribute("role", "button");
    el.setAttribute("tabindex", "0");
    el.setAttribute("aria-label", label + " details");
    const open = () =>
      this.dispatchEvent(new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId: entity } }));
    el.addEventListener("click", open);
    el.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" && ev.key !== " ") return;
      ev.preventDefault();
      open();
    });
  }

  _write(node, value) {
    const put = (el, prop, v) => {
      if (el[prop] !== v) el[prop] = v;
    };
    put(node.text, "textContent", value.text);
    put(node.note, "textContent", value.note || "");
    node.text.setAttribute("class", node.base + (value.look ? " " + value.look : ""));
    node.note.setAttribute("class", node.noteBase + (value.warn ? " warn" : ""));
  }

  _update() {
    const states = this._hass.states;
    const m = ahuModel(this._config, states);
    for (const [key, nodes] of Object.entries(this._nodes))
      for (const node of nodes) this._write(node, m.values[key]);
    for (const [entity, node] of this._extra) {
      const s = states[entity];
      const ok = s && !MISSING.includes(s.state) && !m.offline;
      const text = !ok ? "—" : this._hass.formatEntityState ? this._hass.formatEntityState(s) : s.state;
      this._write(node, { text });
    }
    this._status.textContent = m.status[0];
    this._status.className = "pill " + m.status[1];
    this._writeChips(m);
    if (this._econ) this._econ.toggleAttribute("hidden", !m.economizer);
    this._card.classList.toggle("offline", m.offline);

    const svg = this._svg;
    for (const key of ["oa", "ra"]) this._damper(key, m.percent[key] ?? null);
    for (const key of ["heat", "cool"])
      svg.querySelector("[data-coil=" + key + "]")?.classList.toggle("active", (m.percent[key] ?? 0) > 1);
    svg.querySelector("#wheel").classList.toggle("active", m.proof === true);
    for (const path of svg.querySelectorAll("[data-air]"))
      path.classList.toggle("active", m.flow[path.dataset.air]);
  }

  /** Only what needs attention: each active alarm by name, outputs not in Auto, missing data. */
  _writeChips(m) {
    const names = { oa: "outdoor damper", ra: "return damper", heat: "heating valve", cool: "cooling valve", fan: "supply fan" };
    const chips = m.active.map((label) => [label, "bad"]);
    if (m.manual.length) chips.push(["Not in Auto: " + m.manual.map((k) => names[k] || k).join(", "), "warn"]);
    if (m.override) chips.push(["Override active", "warn"]);
    if (m.missing.length) chips.push(["No data: " + m.missing.join(", "), "warn"]);
    const key = JSON.stringify(chips);
    if (this._drawn.chips === key) return;
    this._drawn.chips = key;
    this._chips.replaceChildren(...chips.map(([text, cls]) => htmlEl("span", "chip " + cls, text)));
  }

  _damper(key, value) {
    if (this._drawn[key] === value) return;
    this._drawn[key] = value;
    const pct = value ?? 0;
    const unit = this._svg.querySelector("#" + key + "-damper-real");
    unit.style.opacity = value === null ? ".42" : "1"; // position unknown
    for (const g of unit.querySelectorAll("[data-louver]")) {
      const d = g.dataset;
      const blade = louver(key, +d.x, +d.y, +d.half, +d.depth, pct);
      for (const face of g.querySelectorAll("[data-face]")) {
        const f = blade.faces[+face.dataset.face];
        face.setAttribute("points", f.points);
        face.style.display = f.visible ? "" : "none";
      }
      g.querySelector("[data-nose]").setAttribute("points", blade.nose);
      g.querySelector("[data-ridge]").setAttribute("d", blade.ridge);
      g.querySelector("[data-seal]").setAttribute("d", blade.seal);
    }
    const angle = ((pct / 100) * Math.PI) / 2 - Math.PI / 4;
    const joints = [];
    for (const arm of unit.querySelectorAll("[data-crank]")) {
      const cx = +arm.dataset.cx;
      const cy = +arm.dataset.cy;
      const x = (cx + (key === "oa" ? 14 * Math.cos(angle) : 12 * Math.sin(angle))).toFixed(2);
      const y = (cy + (key === "oa" ? 14 * Math.sin(angle) : 13 * Math.cos(angle))).toFixed(2);
      arm.setAttribute("d", `M${cx} ${cy}L${x} ${y}`);
      const pin = unit.querySelector(`[data-pin][data-index='${arm.dataset.index}']`);
      pin?.setAttribute("cx", x);
      pin?.setAttribute("cy", y);
      joints.push(x + " " + y);
    }
    const rod = joints.length ? "M" + joints.join("L") : "";
    for (const r of unit.querySelectorAll("[data-rod],[data-rod-hi]")) r.setAttribute("d", rod);
    const act = unit.querySelector("[data-actuator]");
    act?.setAttribute("transform", `rotate(${-90 + 1.8 * pct} ${act.dataset.cx} ${act.dataset.cy})`);
  }
}

if (!customElements.get("bms-pid-switch-card")) customElements.define("bms-pid-switch-card", BmsPidSwitchCard);
if (!customElements.get("bms-ahu-isometric-card")) customElements.define("bms-ahu-isometric-card", BmsAhuIsometricCard);
