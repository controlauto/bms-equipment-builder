/* P&ID cards of generated dashboards (read only: they never call a service).
 *
 * bms-pid-switch-card      one drawing at a time out of several, with a selector; the choice is
 *                          kept in the browser, per machine.
 * bms-ahu-isometric-card   cutaway drawing of an air handling unit with live values.
 * bms-hx-isometric-card    the same for a heat exchanger with its valves and pumps.
 *
 * Every live look needs proof: air and wheel move only with the fan proof on, and a value that
 * is missing shows as a dash, never as zero.
 */
// The parts carry this file's ?v=: a browser never mixes the drawings of two versions.
const load = (name) => import(new URL(name + new URL(import.meta.url).search, import.meta.url).href);
const [{ ART, LOUVER }, { DECKS, PREHEAT_AFTER_FILTER, RETURN_FAN, RETURN_FAN_FRAME, RETURN_FAN_SECTION, RETURN_TEE, SPILL_ACTUATOR }, { hxArt, hxBoxes, IDLE, pipeColors, WATER }] = await Promise.all(
  ["./ahu-isometric-art.js", "./ahu-layouts.js", "./hx-isometric.js"].map(load),
);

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

const CARD_CSS = `
:host{display:block}
ha-card{display:block;background:#0d151d;border:1px solid #1d2a37;border-radius:16px;overflow:hidden;color:#e8eef4;box-shadow:none;font:14px/1.4 Roboto,"Segoe UI",sans-serif;container-type:inline-size}
.head{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 16px}
.name{font-size:20px;font-weight:700;margin-right:auto}
.pill,.chip{border:1px solid #41596a;border-radius:99px;padding:4px 12px;font-size:13px;font-weight:700;color:#b0c3cc;background:#14222c}
.pill.ok{color:#34d399;border-color:#2c7869}
.pill.warn,.chip.warn{color:#fbbf24;border-color:#8c663e}
.pill.bad,.chip.bad{color:#fecaca;border-color:#b94a4a;background:#4a1d20}
[hidden]{display:none!important}
svg{display:block;width:100%;height:auto;max-height:max(320px,min(72vh,calc(100vh - 250px)));background:linear-gradient(#0d2737,#071821)}
.offline svg{opacity:.55}
.note{font-size:17px;font-weight:600;fill:#abc0cc;letter-spacing:.04em}
.reading{font-size:31px;font-weight:750;fill:#f2f8fb;font-variant-numeric:tabular-nums}
.minor{font-size:18px;fill:#9db1bc}
.minor.warn{fill:#fbbf24;font-weight:700}
.reading.run{fill:#34d399}.reading.fault{fill:#f87171}.reading.wait{fill:#fbbf24}
.callout{fill:#102b3a;stroke:#456475;stroke-width:1.2}
.badge{fill:#123b35;stroke:#34d399;stroke-width:1.5}.badgetext{font-size:18px;font-weight:700;fill:#6ee7b7}
.leader{fill:none;stroke:#83acbe;stroke-width:1.2;stroke-dasharray:3 4}
[data-entity]{cursor:pointer}[data-entity]:focus-visible{outline:2px solid #38bdf8}
.air{stroke:#6bddff;stroke-width:4;stroke-linecap:round;stroke-dasharray:12 14;fill:none;opacity:0;transition:opacity .25s}
.air.active{opacity:.85;animation:flow 1.1s linear infinite}
@keyframes flow{to{stroke-dashoffset:-52}}
.wheel{transform-box:fill-box;transform-origin:50% 50%}
.wheel.active{animation:spin 1.1s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.pipe,.tube{transition:stroke 1.2s}
.stream{fill:none;stroke:#f2fafd;stroke-width:3;stroke-linecap:round;stroke-dasharray:10 16;opacity:0;transition:opacity .25s}
.stream.thin{stroke-width:2}.stream.steam{stroke:#ffedc9;stroke-dasharray:14 12}.stream.back{stroke-dasharray:3 23}
.stream.active{opacity:.8;animation:flow 1.1s linear infinite}.stream.steam.active{animation-duration:.7s}.stream.back.active{animation-duration:2.4s}
[data-coil]{transition:filter .4s;filter:saturate(.35) brightness(.82)}
[data-coil=heat].active{filter:drop-shadow(0 0 8px #f08b4c)}
[data-coil=cool].active{filter:drop-shadow(0 0 8px #5dc7ff)}
.values{display:none;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;padding:10px}
.values.extra{display:grid}
.cell{background:#0b131b;border:1px solid #243445;border-radius:10px;padding:8px 11px;min-width:0}
.cell .l{color:#8ea0b1;font-size:12px;font-weight:600}
.cell .v{font-size:20px;font-weight:750;font-variant-numeric:tabular-nums}
.cell .s{color:#8ea0b1;font-size:12px}.cell .s.warn{color:#fbbf24;font-weight:700}
.foot{padding:0 16px 10px;color:#7d8fa1;font-size:11px}
@container (max-width:959px){
.labels{display:none}
.values{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
svg{max-height:none}
.head{padding:10px}}
@media(prefers-reduced-motion:reduce){.air.active,.wheel.active,.stream.active{animation:none}[data-coil]{transition:none}}`;

const SVG = "http://www.w3.org/2000/svg";

/* Value boxes: key, label, box (x, y, width), accent colour, leader line, kind. A box exists only
 * when its point is mapped. "sub" is a second value in the same box. */
const SINGLE = [
  { key: "outdoor", label: "OUTSIDE AIR", x: 24, y: 378, w: 190, color: "#65c7e6", kind: "temp", leader: "M129 446V456L129 482" },
  { key: "post", label: "AFTER PREHEAT", x: 262, y: 378, w: 200, color: "#e4a063", kind: "temp", leader: "M433 446V480" },
  { key: "mixed", label: "MIXED AIR", x: 772, y: 397, w: 190, color: "#83d5c6", kind: "temp", leader: "M772 431H631V452" },
  { key: "ra", label: "RETURN DAMPER", x: 772, y: 322, w: 210, color: "#a5c9ff", kind: "percent", leader: "M772 350H738" },
  { key: "supply", label: "SUPPLY AIR", x: 1522, y: 378, w: 300, color: "#8dd9e9", kind: "temp", sub: "sp", subLabel: "SP", leader: "M1522 412H1502V458" },
  { key: "ret", label: "RETURN AIR", x: 1264, y: 32, w: 190, color: "#a5c9ff", kind: "temp", leader: "M1454 66H1490V104" },
  { key: "oa", label: "OUTDOOR DAMPER", x: 40, y: 808, w: 250, color: "#65c7e6", kind: "percent", sub: "minOa", subLabel: "MIN" },
  { key: "heat", label: "HEATING VALVE", x: 306, y: 808, w: 250, color: "#e4a063", kind: "percent" },
  { key: "filter", label: "FILTER DP", x: 572, y: 808, w: 240, color: "#708c9a", kind: "number" },
  { key: "cool", label: "COOLING VALVE", x: 828, y: 808, w: 250, color: "#76b9e6", kind: "percent" },
  { key: "fan", label: "SUPPLY FAN", x: 1094, y: 808, w: 380, color: "#b3cbd5", kind: "fan" },
  { key: "static", label: "DUCT STATIC", x: 1490, y: 808, w: 340, color: "#708c9a", kind: "number", sub: "staticSp", subLabel: "SP" },
];
const RETURN_BOXES = [
  { key: "ea", label: "SPILL / EXHAUST DAMPER", x: 40, y: 36, w: 300, color: "#a5c9ff", kind: "percent", leader: "M210 104V128" },
  { key: "rf", label: "RETURN FAN", x: 880, y: 32, w: 330, color: "#b3cbd5", kind: "fan", proof: "rfProof", command: "rfCommand" },
];
SINGLE.push(...RETURN_BOXES);
const keep = (keys) => SINGLE.filter((b) => keys.includes(b.key));
const DUAL = [
  ...keep(["outdoor", "mixed", "ra", "ret", "ea", "rf"]),
  { key: "post", label: "AFTER PREHEAT", x: 1016, y: 386, w: 200, color: "#e4a063", kind: "temp", leader: "M1052 454V466" },
  { key: "hotTemp", label: "HOT DECK", x: 1560, y: 372, w: 190, color: "#e4a063", kind: "temp", leader: "M1750 406H1802V458" },
  { key: "oa", label: "OUTDOOR DAMPER", x: 40, y: 808, w: 230, color: "#65c7e6", kind: "percent", sub: "minOa", subLabel: "MIN" },
  { key: "pre", label: "PREHEAT VALVE", x: 284, y: 808, w: 220, color: "#e4a063", kind: "percent" },
  { key: "filter", label: "FILTER DP", x: 518, y: 808, w: 210, color: "#708c9a", kind: "number" },
  { key: "fan", label: "SUPPLY FAN", x: 742, y: 808, w: 330, color: "#b3cbd5", kind: "fan" },
  { key: "heat", label: "HOT DECK VALVE", x: 1086, y: 808, w: 250, color: "#e4a063", kind: "percent" },
  { key: "cool", label: "COLD DECK VALVE", x: 1350, y: 808, w: 260, color: "#76b9e6", kind: "percent" },
  { key: "supply", label: "SUPPLY AIR", x: 1624, y: 808, w: 336, color: "#8dd9e9", kind: "temp", sub: "sp", subLabel: "SP", leader: "M1802 808V724" },
];
const boxesOf = (config) => (config.layout === "dual_deck" ? DUAL : SINGLE);
const HEAT_IN_MAIN_CASING = PREHEAT_AFTER_FILTER;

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
  const [ux, uy, vx, vy] = kind !== "ra" ? [sn, cs, cs, -sn] : [cs, sn, -sn, cs];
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
      return { points: join(v), visible: kind !== "ra" ? area > 0.005 : area < -0.005 };
    }),
    nose: join(near),
    ridge: "M" + near[2].join(" ") + "L" + far[2].join(" "),
    seal: "M" + near[4].join(" ") + "L" + far[4].join(" "),
  };
}

/** Reads a card's mapped entities: a value that is missing or not plausible is null. */
function reader(config, states) {
  const ents = config.entities || {};
  const raw = (id) => {
    const v = id && states[id] ? states[id].state : undefined;
    return typeof v === "string" && !MISSING.includes(v) ? v : null;
  };
  // Controllers also report a proof as a number.
  const flag = (id) => ({ on: true, off: false, 1: true, 0: false, "1.0": true, "0.0": false })[raw(id)] ?? null;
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
  /** The temperature in °F, whatever its unit, to choose a colour. */
  const degF = (id) => {
    const v = temp(id);
    return v !== null && unit(id).includes("C") ? v * 1.8 + 32 : v;
  };
  const show = (v, u, d = 1) => (v === null ? "—" : v.toFixed(d) + (u ? " " + u : ""));

  const alarms = (config.alarms || []).map((x) => ({ label: x.label, on: flag(x.entity) }));
  const active = offline ? [] : alarms.filter((x) => x.on === true).map((x) => x.label);
  const setpoint = (box) => {
    const id = ents[box.sub];
    return box.subLabel + " " + (box.kind === "temp" ? show(temp(id), unit(id)) : show(num(id), unit(id), box.kind === "percent" ? 0 : 2));
  };
  /** One value box: text, note and whether the note needs attention. */
  const value = (box, out) => {
    const id = ents[box.key];
    let text;
    if (box.kind === "temp") text = show(temp(id), unit(id));
    else if (box.kind === "percent") {
      out.percent[box.key] = percent(box.key);
      text = show(out.percent[box.key], "%", 0);
    } else text = show(num(id), unit(id), 2);
    if (text === "—") out.missing.push(box.label.toLowerCase());
    const mode = modeOf(box.key);
    if (mode) return { text, note: mode.value === null ? "MODE ?" : mode.value.toUpperCase(), warn: mode.value !== "auto" };
    return { text, note: box.sub && ents[box.sub] ? setpoint(box) : "", warn: false };
  };
  /** A fan or pump: running only with its proof, never from the command alone. */
  const machine = (key, proof, command, details) => {
    const mode = modeOf(key);
    if (mode && mode.value !== "auto") details.unshift(mode.value === null ? "MODE ?" : mode.value.toUpperCase());
    const [text, look] =
      proof === true ? ["RUNNING", "run"]
      : proof === null ? ["NO PROOF DATA", "wait"]
      : command === true ? ["NOT PROVEN", "wait"]
      : ["STOPPED", ""];
    return { text, look, note: details.join(" · "), warn: Boolean(mode) && mode.value !== "auto" };
  };
  /** One status for the machine: its own status entity when it has one, never a second opinion. */
  const status = (fallback) => {
    const own = offline ? null : raw(ents.status);
    const level = states[ents.status]?.attributes?.level;
    if (offline) return ["CONTROLLER OFFLINE", "bad"];
    if (own) {
      const known = { ok: "ok", warn: "warn", bad: "bad" }[level];
      return [own, active.length ? "bad" : known || (level === undefined && fallback.look === "run" ? "ok" : "")];
    }
    if (active.length) return ["ALARM", "bad"];
    return [fallback.text, { run: "ok", wait: "warn" }[fallback.look] || ""];
  };
  const manual = () =>
    Object.keys(config.modes || {}).filter((k) => {
      const v = modeOf(k)?.value;
      return v !== null && v !== undefined && v !== "auto";
    });
  return { ents, raw, flag, unit, offline, num, temp, degF, percent, show, active, value, machine, status, manual };
}

const mix = (stops, v) => {
  const i = stops.findIndex(([at]) => v <= at);
  if (i === 0) return stops[0][1];
  if (i < 0) return stops[stops.length - 1][1];
  const [[a, from], [b, to]] = [stops[i - 1], stops[i]];
  const part = (c, k) => parseInt(c.slice(1 + 2 * k, 3 + 2 * k), 16);
  const f = (v - a) / (b - a);
  return "#" + [0, 1, 2].map((k) => Math.round(part(from, k) + (part(to, k) - part(from, k)) * f).toString(16).padStart(2, "0")).join("");
};
export const AIR_SCALE = [[20, "#6f9dff"], [40, "#69c0ff"], [55, "#7fdcf0"], [65, "#a9e4d4"], [73, "#efe0a6"], [83, "#ffc27a"], [95, "#ff9a5c"], [115, "#ff6d4a"]];
const NO_AIR_TEMPERATURE = "#d3e0e6";
const NO_TEMPERATURE = "#7f97a6"; // it moves, but its temperature is not known
/** The water that leaves is red only when it is warmer than the water that arrives. */
export const waterColors = ({ ret, supply }) => ({
  ret: ret === null ? NO_TEMPERATURE : WATER.cool,
  supply: supply === null ? NO_TEMPERATURE : ret !== null && supply <= ret + 0.5 ? WATER.cool : WATER.warm,
});
export const airColor = (f) => (f === null || f === undefined ? NO_AIR_TEMPERATURE : mix(AIR_SCALE, f));

/** Everything the drawing shows, computed from Home Assistant states (no DOM). */
export function ahuModel(config, states) {
  const { ents, flag, unit, offline, num, degF, show, active, value, machine, status, manual } = reader(config, states);
  const live = (id) => (offline ? null : flag(id));
  const proof = live(ents.proof);
  const command = live(ents.command);
  const out = { offline, proof, active, values: {}, percent: {}, missing: [] };
  for (const box of boxesOf(config)) if (box.kind !== "fan" && ents[box.key]) out.values[box.key] = value(box, out);

  const details = [];
  if (ents.amps) details.push(show(num(ents.amps), "A"));
  if (ents.speed) details.push(show(num(ents.speed), unit(ents.speed)));
  out.values.fan = machine("fan", proof, command, details);
  if (proof === null && ents.proof) out.missing.push("fan proof");
  out.returnProof = live(ents.rfProof);
  if (ents.rfProof || ents.rfCommand) out.values.rf = machine("rf", out.returnProof, live(ents.rfCommand), []);
  if (out.returnProof === null && ents.rfProof) out.missing.push("return fan proof");

  out.status = status(out.values.fan);
  out.override = !offline && flag(ents.override) === true;
  out.manual = manual();
  out.economizer = !offline && flag(ents.economizer) === true && command !== false && proof !== false;
  const moving = proof === true;
  // Without a damper the branch is always open.
  const open = (key) => (ents[key] ? (out.percent[key] ?? 0) > 2 : true);
  out.flow = {
    main: moving,
    oa: moving && open("oa"),
    ra: moving && open("ra"),
    ea: (moving || out.returnProof === true) && Boolean(ents.ea) && open("ea"),
  };
  // Each stream takes the colour of its nearest known temperature, never one from another stream.
  const at = Object.fromEntries(["outdoor", "post", "mixed", "ret", "supply", "hotTemp"].map((k) => [k, degF(ents[k])]));
  out.air = {
    oa: at.outdoor, ra: at.ret, ea: at.ret, mix: at.mixed, supply: at.supply, hot: at.hotTemp, cold: null, // no cold deck sensor
    after: config.layout !== "dual_deck" ? at.supply : at.post ?? ((out.percent.pre ?? 0) > 1 ? null : at.mixed),
    oa2: config.heating === "preheat" && config.layout !== "dual_deck" ? at.post : at.outdoor,
  };
  out.temps = Object.fromEntries(Object.entries(at).map(([k, f]) => [k, f === null ? null : airColor(f)]));
  if (offline) out.missing = [];
  return out;
}

/** The same for a heat exchanger: water moves with a pump proof, the primary with an open valve. */
export function hxModel(config, states) {
  const { ents, raw, flag, offline, num, temp, degF, unit, show, active, value, machine, status, manual } = reader(config, states);
  const live = (id) => (offline ? null : flag(id));
  const out = { offline, active, values: {}, percent: {}, missing: [], pumps: {} };
  for (const box of hxBoxes(config)) if (box.kind !== "pump" && ents[box.key]) out.values[box.key] = value(box, out);
  if (ents.valveFb && out.values.valve) {
    value({ key: "valveFb", label: "valve position", kind: "percent" }, out);
    const position = "FB " + show(out.percent.valveFb, "%", 0);
    out.values.valve.note = [out.values.valve.note, position].filter(Boolean).join(" · ");
  }
  // The lead pump is named only when the value says which one it is.
  const lead = String((offline ? null : raw(ents.lead)) ?? "").trim().toLowerCase();
  // A bare 1 may also be the second pump of a 0/1 value, unless the entity starts at 1.
  const fromOne = Number(states[ents.lead]?.attributes?.min) >= 1;
  const leads = {
    a: /^(pump\s*|p-?)?a$|^(pump\s*|p-?)1$/.test(lead) || (fromOne && Number(lead) === 1),
    b: /^(pump\s*|p-?)?b$|^(pump\s*|p-?)?2(\.0)?$/.test(lead),
  };
  for (const key of ["a", "b"]) {
    if (!ents[key + "Proof"] && !ents[key + "Command"]) continue;
    const proof = live(ents[key + "Proof"]);
    const details = [];
    if (leads[key]) details.push("LEAD");
    if (ents[key + "Amps"]) details.push(show(num(ents[key + "Amps"]), "A"));
    out.pumps[key] = proof === true;
    out.values[key] = machine(key, proof, live(ents[key + "Command"]), details);
    if (proof === null && ents[key + "Proof"]) out.missing.push("pump " + key + " proof");
  }
  const states_ = Object.keys(out.pumps).map((k) => out.values[k]);
  const best = states_.find((v) => v.look === "run") || states_.find((v) => v.look === "wait") || states_[0] || { text: "NO PUMP DATA", look: "" };
  out.status = status(best);
  out.override = !offline && flag(ents.override) === true;
  out.manual = manual();
  const opening = (key) => (out.percent[key] ?? 0) > 1;
  const water = Object.values(out.pumps).some(Boolean);
  const valve = opening("valve") || opening("valveFb");
  out.flow = { water, a: out.pumps.a === true, b: out.pumps.b === true };
  out.flow.v1 = ents.valve1 ? opening("valve1") : valve;
  out.flow.v2 = opening("valve2");
  out.flow.primary = out.flow.v1 || out.flow.v2;
  const [s, t] = [temp(ents.supply), temp(ents.ret)];
  /** true: it moves; false: it does not, or its signal has no data; null: no signal is mapped. */
  const proofs = Object.keys(out.pumps);
  const pump = (k) => (ents[k + "Proof"] ? live(ents[k + "Proof"]) === true : null);
  const opened = (...keys) => {
    const mapped = keys.filter((k) => ents[k]);
    return mapped.length ? mapped.some((k) => (out.percent[k] ?? 0) > 1) : null;
  };
  const single = opened("valve", "valveFb");
  out.moves = {
    water: proofs.length ? proofs.some((k) => pump(k) === true) : null,
    a: pump("a"),
    b: pump("b"),
    v1: ents.valve1 ? opened("valve1") : single,
    v2: ents.valve2 ? opened("valve2") : false,
  };
  out.moves.primary = out.moves.v1 || out.moves.v2 || (out.moves.v1 === null ? null : false);
  out.opening = Math.max(out.percent.valve1 ?? out.percent.valve ?? out.percent.valveFb ?? 0, out.percent.valve2 ?? 0);
  out.water = { ret: degF(ents.ret), supply: degF(ents.supply) };
  out.temps = waterColors(out.water);
  if (ents.outdoor) out.temps.outdoor = degF(ents.outdoor) === null ? null : airColor(degF(ents.outdoor));
  out.delta = s !== null && t !== null ? "ΔT " + show(s - t, unit(ents.supply)) : "";
  if (offline) out.missing = [];
  return out;
}

/** Frame shared by the isometric cards: title, status, value boxes, narrow layout. */
class IsometricCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  setConfig(config) {
    if (!config || typeof config.entities !== "object" || !config.entities)
      throw new Error("isometric card needs entities");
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
    const style = htmlEl("style", "", CARD_CSS);
    const card = document.createElement("ha-card");
    this._card = card;
    const head = htmlEl("div", "head");
    this._status = htmlEl("span", "pill");
    this._chips = htmlEl("span");
    this._chips.style.display = "contents";
    head.append(htmlEl("span", "name", c.title || ""), this._chips, this._status);

    const svg = svgEl("svg", { viewBox: this._viewBox(), role: "img", "aria-label": (c.title || this._what) + ", isometric schematic, not to scale" });
    this._svg = svg;
    this._draw(svg);

    const labels = svgEl("g", { class: "labels" });
    const values = htmlEl("div", "values");
    this._nodes = {};
    for (const box of this._boxes()) {
      const entity = c.entities[box.proof || (box.key === "fan" ? "proof" : box.key)] || c.entities[box.command];
      if (!entity) continue;
      this._nodes[box.key] = [this._callout(labels, box, entity), this._cell(values, box.label, entity)];
    }
    this._more(labels);
    svg.append(labels);

    // Mapped points with no place on this drawing are listed, never dropped.
    const extra = htmlEl("div", "values extra");
    this._extra = (c.extra || []).map((e) => [e.entity, this._cell(extra, e.label, e.entity)]);
    extra.hidden = !this._extra.length;

    card.append(head, svg, values, extra, htmlEl("div", "foot", this._foot));
    root.append(style, card);
  }

  _callout(parent, box, entity) {
    const g = svgEl("g");
    if (box.leader) g.append(svgEl("path", { d: box.leader, class: "leader" }));
    const accent = svgEl("rect", { x: box.x + 1, y: box.y + 9, width: 4, height: 50, rx: 2, fill: box.color });
    const text = svgEl("text", { x: box.x + 12, y: box.y + 54, class: "reading" }, "—");
    const note = svgEl("text", { x: box.x + box.w - 10, y: box.y + 53, class: "minor", "text-anchor": "end" });
    g.append(
      svgEl("rect", { x: box.x, y: box.y, width: box.w, height: 68, rx: 9, class: "callout" }),
      accent,
      svgEl("text", { x: box.x + 12, y: box.y + 23, class: "note" }, box.label),
      text,
      note
    );
    this._moreInfo(g, entity, box.label);
    parent.append(g);
    return { text, note, accent, room: box.w - 26, base: "reading", noteBase: "minor" };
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
    if (node.room) {
      // a long value gets smaller letters, it never leaves its box
      const need = String(value.text).length * 17.4 + String(value.note || "").length * 9.4;
      node.text.style.fontSize = need > node.room ? Math.max(17, Math.floor((31 * node.room) / need)) + "px" : "";
    }
    node.text.setAttribute("class", node.base + (value.look ? " " + value.look : ""));
    node.note.setAttribute("class", node.noteBase + (value.warn ? " warn" : ""));
  }

  _update() {
    const states = this._hass.states;
    const m = this._model(this._config, states);
    for (const [key, nodes] of Object.entries(this._nodes))
      for (const node of nodes) {
        this._write(node, m.values[key]);
        if (node.accent && m.temps && key in m.temps) node.accent.style.fill = m.temps[key] || NO_TEMPERATURE;
      }
    for (const [entity, node] of this._extra) {
      const s = states[entity];
      const ok = s && !MISSING.includes(s.state) && !m.offline;
      const text = !ok ? "—" : this._hass.formatEntityState ? this._hass.formatEntityState(s) : s.state;
      this._write(node, { text });
    }
    this._status.textContent = m.status[0];
    this._status.className = "pill " + m.status[1];
    this._writeChips(m);
    this._card.classList.toggle("offline", m.offline);

    this._animate(m);
  }

  /** Only what needs attention: each active alarm by name, outputs not in Auto, missing data. */
  _writeChips(m) {
    const names = Object.fromEntries(this._boxes().map((b) => [b.key, b.label.toLowerCase()]));
    names.valve ??= "control valve"; // two valves with one common mode
    const chips = m.active.map((label) => [label, "bad"]);
    if (m.manual.length) chips.push(["Not in Auto: " + m.manual.map((k) => names[k] || k).join(", "), "warn"]);
    if (m.override) chips.push(["Override active", "warn"]);
    if (m.missing.length) chips.push(["No data: " + m.missing.join(", "), "warn"]);
    const key = JSON.stringify(chips);
    if (this._drawn.chips === key) return;
    this._drawn.chips = key;
    this._chips.replaceChildren(...chips.map(([text, cls]) => htmlEl("span", "chip " + cls, text)));
  }
}

class BmsAhuIsometricCard extends IsometricCard {
  _what = "Air handling unit";
  _foot = "Schematic, not to scale. Damper blades follow the mapped signal, which may be a command.";
  _model = ahuModel;

  get _dual() {
    return this._config.layout === "dual_deck";
  }

  _viewBox() {
    return this._dual ? "0 24 1984 864" : "0 24 1872 864";
  }

  _boxes() {
    return boxesOf(this._config);
  }

  _draw(svg) {
    svg.innerHTML = ART; // constant artwork, no configuration or state in it
    this._shape(svg);
    // each stream has its own arrow head, so the head takes the colour of its stream
    const arrow = svg.querySelector("#arrow");
    svg.querySelectorAll(".air[marker-end]").forEach((path, i) => {
      const head = arrow.cloneNode(true);
      head.id = path.dataset.marker = "arrow-" + i;
      arrow.after(head);
      path.setAttribute("marker-end", "url(#arrow-" + i + ")");
    });
    for (const g of svg.querySelectorAll("[data-louver]")) g.innerHTML = LOUVER;
  }

  /** The economizer badge, when the machine reports it. */
  _more(labels) {
    const c = this._config;
    if (c.entities.economizer) {
      this._econ = svgEl("g");
      this._econ.append(
        svgEl("rect", { x: 1052, y: 334, width: 250, height: 38, rx: 19, class: "badge" }),
        svgEl("text", { x: 1177, y: 359, "text-anchor": "middle", class: "badgetext" }, "ECONOMIZER ACTIVE")
      );
      labels.append(this._econ);
    }
  }

  /** Draw the unit this machine is: only its own coils, dampers and fans, where it has them. */
  _shape(svg) {
    const c = this._config;
    const e = c.entities;
    const part = (sel) => svg.querySelector(sel);
    const add = (before, markup) => {
      const g = svgEl("g");
      g.innerHTML = markup;
      before.before(g);
      return g;
    };
    part("#wheel").setAttribute("class", "wheel");
    const heat = part("[data-coil=heat]");
    const cool = part("[data-coil=cool]");
    const casing = part("[data-part=discharge]").parentNode;
    const fan = part("#wheel").parentNode;
    if (e.rfProof || e.rfCommand) {
      const copy = fan.cloneNode(true);
      copy.dataset.part = "return-fan";
      copy.setAttribute("transform", RETURN_FAN);
      for (const n of copy.querySelectorAll("[id]")) n.removeAttribute("id");
      add(casing, RETURN_FAN_SECTION);
      casing.before(copy);
      add(casing, RETURN_FAN_FRAME);
    }
    if (e.ea) {
      const elbow = [...svg.querySelectorAll("[data-part=elbow]")];
      add(elbow[0], RETURN_TEE);
      for (const g of elbow) g.remove();
      const actuator = part("[data-actuator=oa]").parentNode.cloneNode(true);
      actuator.setAttribute("transform", SPILL_ACTUATOR);
      actuator.querySelector("[data-actuator]").dataset.actuator = "ea";
      part("#ea-damper-real").append(actuator);
    }
    if (this._dual) {
      // Mixed air, filter, preheat coil, fan, then the hot and the cold deck.
      const [first, ...rest] = svg.querySelectorAll("[data-part=discharge]");
      add(first, DECKS);
      for (const g of [first, ...rest]) g.remove();
      part("[data-stream=supply]").remove();
      if (e.pre || e.post) {
        heat.dataset.coil = "pre";
        heat.setAttribute("transform", PREHEAT_AFTER_FILTER);
        cool.before(heat);
      } else heat.remove();
      cool.remove();
      part("[data-part=pan]").remove();
      const supply = part("[data-part=sensor-supply]");
      if (e.hotTemp) {
        supply.dataset.part = "sensor-hot";
        supply.setAttribute("transform", "translate(1386 -4) scale(.76923 1) translate(-1155.4 0)");
      } else supply.remove();
      if (e.post) part("[data-part=sensor-post]").setAttribute("transform", "translate(809 -18) scale(.76923 1) translate(-333.4 0)");
      else part("[data-part=sensor-post]").remove();
    } else {
      if (c.heating === "main") {
        heat.setAttribute("transform", HEAT_IN_MAIN_CASING);
        cool.before(heat);
      } else if (c.heating !== "preheat") heat.remove();
      if (!c.cooling) {
        cool.remove();
        part("[data-part=pan]").remove();
      }
      for (const key of ["post", "supply"]) if (!e[key]) part("[data-part=sensor-" + key + "]").remove();
    }
    for (const key of ["outdoor", "mixed", "ret"]) if (!e[key]) part("[data-part=sensor-" + key + "]").remove();
    for (const key of ["oa", "ra"]) if (!e[key]) part("#" + key + "-damper-real").remove();
  }

  _animate(m) {
    if (this._econ) this._econ.toggleAttribute("hidden", !m.economizer);
    const svg = this._svg;
    for (const key of ["oa", "ra", "ea"]) this._damper(key, m.percent[key] ?? null);
    for (const key of ["heat", "cool", "pre"])
      svg.querySelector("[data-coil=" + key + "]")?.classList.toggle("active", (m.percent[key] ?? 0) > 1);
    svg.querySelector("#wheel").classList.toggle("active", m.proof === true);
    svg.querySelector("[data-part=return-fan] .wheel")?.classList.toggle("active", m.returnProof === true);
    for (const path of svg.querySelectorAll("[data-air]")) {
      path.classList.toggle("active", Boolean(m.flow[path.dataset.air]));
      const color = airColor(m.air[path.dataset.stream || path.dataset.air]);
      path.style.stroke = color;
      const marker = path.dataset.marker && svg.querySelector("#" + path.dataset.marker + " path");
      if (marker) marker.style.cssText = `fill:none;stroke:${color}`;
    }
  }

  _damper(key, value) {
    if (this._drawn[key] === value) return;
    this._drawn[key] = value;
    const pct = value ?? 0;
    const unit = this._svg.querySelector("#" + key + "-damper-real");
    if (!unit) return; // this machine has no such damper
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
      const x = (cx + (key !== "ra" ? 14 * Math.cos(angle) : 12 * Math.sin(angle))).toFixed(2);
      const y = (cy + (key !== "ra" ? 14 * Math.sin(angle) : 13 * Math.cos(angle))).toFixed(2);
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

class BmsHxIsometricCard extends IsometricCard {
  _what = "Heat exchanger";
  _foot = "Schematic, not to scale. Water moves with a pump proof; the primary side with an open valve.";
  _model = hxModel;

  _viewBox() {
    return "0 0 1872 830";
  }

  _boxes() {
    return hxBoxes(this._config);
  }

  _draw(svg) {
    svg.innerHTML = hxArt(this._config);
  }

  _more(labels) {
    this._delta = svgEl("text", { x: 1188, y: 596, "text-anchor": "middle", class: "note" });
    labels.append(this._delta);
  }

  _animate(m) {
    this._delta.textContent = m.delta;
    const primary = pipeColors(this._config);
    const color = { ret: m.temps.ret, "supply-water": m.temps.supply, supply: primary.supply, back: primary.back };
    for (const el of this._svg.querySelectorAll("[data-pipe]")) {
      const moves = m.offline ? null : m.moves[el.dataset.pipe];
      el.style.stroke = m.offline || moves === false ? IDLE : color[el.dataset.side];
    }
    const wet = !m.offline && m.moves.water !== false;
    this._svg.querySelector("#tubes .in").style.stopColor = color.ret;
    this._svg.querySelector("#tubes .out").style.stopColor = color["supply-water"];
    for (const el of this._svg.querySelectorAll(".tube")) el.style.stroke = wet ? "url(#tubes)" : IDLE;
    this._svg.querySelector("[data-shell]").style.opacity = m.flow.primary ? (0.1 + 0.3 * (m.opening / 100)).toFixed(2) : 0;
    for (const el of this._svg.querySelectorAll("[data-valve]")) el.style.opacity = m.flow[el.dataset.valve] ? 0.8 : 0;
    for (const el of this._svg.querySelectorAll("[data-light]"))
      el.style.fill = { run: "#34d399", wait: "#fbbf24" }[m.values[el.dataset.light]?.look] || "#51697a";
    for (const el of this._svg.querySelectorAll("[data-flow]")) el.classList.toggle("active", Boolean(m.flow[el.dataset.flow]));
    for (const el of this._svg.querySelectorAll("[data-pump]")) el.classList.toggle("active", m.pumps[el.dataset.pump] === true);
  }
}

if (!customElements.get("bms-pid-switch-card")) customElements.define("bms-pid-switch-card", BmsPidSwitchCard);
if (!customElements.get("bms-ahu-isometric-card")) customElements.define("bms-ahu-isometric-card", BmsAhuIsometricCard);
if (!customElements.get("bms-hx-isometric-card")) customElements.define("bms-hx-isometric-card", BmsHxIsometricCard);
