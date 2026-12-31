/* Heat exchanger drawing (schematic, not to scale): shell and tube exchanger, one or two control
 * valves, and only the pumps the machine has. Static SVG markup built from the configuration;
 * every live look (streams, impellers, values) is applied by pid-cards.js. */

const MEDIUM = {
  steam: { pipe: "#b9803f", in: "STEAM SUPPLY", out: "CONDENSATE RETURN", back: "#8196a3", valve: "STEAM VALVE" },
  water: { pipe: "#cf7030", in: "PRIMARY HOT WATER SUPPLY", out: "PRIMARY WATER RETURN", back: "#8a5a4c", valve: "PRIMARY VALVE" },
  primary: { pipe: "#a9743f", in: "PRIMARY SUPPLY", out: "PRIMARY RETURN", back: "#7d6a58", valve: "CONTROL VALVE" },
};
const PUMP_X = { a: 200, b: 600 };

/** Water: blue from the building, red to the building. Amber is left to steam. */
export const WATER = { cool: "#3b8ed0", warm: "#dc4a3a" };

/** Colour of a pipe with nothing moving in it. */
export const IDLE = "#34495a";
export const pipeColors = (config) => ({ supply: medium(config).pipe, back: medium(config).back });

const medium = (config) => MEDIUM[config.medium] || MEDIUM.primary;
const pumpsOf = (config) => ["a", "b"].filter((k) => config.entities[k + "Proof"] || config.entities[k + "Command"]);
const twoValves = (config) => Boolean(config.entities.valve1 && config.entities.valve2);

/** Value boxes of the drawing, as in the air handling unit card. */
export function hxBoxes(config) {
  const m = medium(config);
  const pump = (key, name) => ({
    key, label: "PUMP " + name, x: PUMP_X[key] - 40, y: 750, w: 296, color: "#b3cbd5", kind: "pump",
    proof: key + "Proof", command: key + "Command",
  });
  const valves = twoValves(config)
    ? [
        { key: "valve1", label: m.valve + " 1", x: 760, y: 128, w: 210, color: "#e4a063", kind: "percent", leader: "M970 162H988" },
        { key: "valve2", label: m.valve + " 2", x: 1442, y: 128, w: 210, color: "#e4a063", kind: "percent", leader: "M1442 162H1422" },
      ]
    : [{ key: "valve", label: m.valve, x: 1442, y: 128, w: 240, color: "#e4a063", kind: "percent", leader: "M1442 162H1422" }];
  if (!twoValves(config) && !config.entities.valve) valves[0].key = "valveFb";
  return [
    { key: "ret", label: "RETURN WATER", x: 24, y: 76, w: 210, color: "#7fb4cc", kind: "temp", leader: "M52 144V194" },
    ...valves,
    { key: "supply", label: "SUPPLY WATER", x: 1560, y: 268, w: 290, color: "#e08a6a", kind: "temp", sub: "sp", subLabel: "SP", leader: "M1700 336V372" },
    { key: "dp", label: "WATER DP", x: 1640, y: 470, w: 210, color: "#708c9a", kind: "number", leader: "M1680 470V416" },
    ...pumpsOf(config).map((k) => pump(k, k.toUpperCase())),
    { key: "outdoor", label: "OUTSIDE AIR", x: 886, y: 750, w: 210, color: "#65c7e6", kind: "temp" },
  ];
}

const DEFS = `<defs>
<linearGradient id="shell" x2="0" y2="1"><stop stop-color="#6d8592"/><stop offset=".16" stop-color="#d5e0e3"/><stop offset=".34" stop-color="#9db1ba"/><stop offset=".72" stop-color="#546e7b"/><stop offset="1" stop-color="#2b4350"/></linearGradient>
<linearGradient id="head" x2="0" y2="1"><stop stop-color="#5a7280"/><stop offset=".18" stop-color="#b5c5cb"/><stop offset=".4" stop-color="#7d95a0"/><stop offset="1" stop-color="#22394a"/></linearGradient>
<linearGradient id="flange" x2="0" y2="1"><stop stop-color="#93a8b1"/><stop offset=".2" stop-color="#eef4f4"/><stop offset=".55" stop-color="#8fa5ae"/><stop offset="1" stop-color="#3d5764"/></linearGradient>
<linearGradient id="motor" x2="0" y2="1"><stop stop-color="#6f8f9f"/><stop offset=".2" stop-color="#b9d0d9"/><stop offset=".5" stop-color="#587888"/><stop offset="1" stop-color="#1f3846"/></linearGradient>
<linearGradient id="top" x2="1" y2="1"><stop stop-color="#51697a"/><stop offset="1" stop-color="#2c4252"/></linearGradient>
<linearGradient id="front" x2="0" y2="1"><stop stop-color="#7f97a3"/><stop offset="1" stop-color="#33495a"/></linearGradient>
<linearGradient id="guard" x2="0" y2="1"><stop stop-color="#f0b35e"/><stop offset=".5" stop-color="#d1812f"/><stop offset="1" stop-color="#8b4f1d"/></linearGradient>
<radialGradient id="volute" cx=".38" cy=".3"><stop stop-color="#dbe6e9"/><stop offset=".45" stop-color="#8fa7b2"/><stop offset="1" stop-color="#3a5464"/></radialGradient>
<radialGradient id="eye"><stop stop-color="#0d1e28"/><stop offset="1" stop-color="#2c4757"/></radialGradient>
<linearGradient id="tubes" gradientUnits="userSpaceOnUse" x1="1020" y1="0" x2="1338" y2="0"><stop class="in" stop-color="#5d7486"/><stop class="out" offset="1" stop-color="#5d7486"/></linearGradient>
<filter id="drop" x="-20%" y="-20%" width="150%" height="150%"><feDropShadow dx="2" dy="10" stdDeviation="8" flood-color="#000c14" flood-opacity=".65"/></filter>
</defs>`;

const text = (x, y, t, anchor = "start") => `<text x="${x}" y="${y}" class="note" text-anchor="${anchor}">${t}</text>`;

/** What moves inside a pipe while it flows. Drawn after all the equipment, so no other pipe, valve
 * or flange interrupts it, and once per stretch, so two pumps never draw over each other. */
const stream = (d, flow, side) => `<path class="stream ${side}" data-flow="${flow}" d="${d}"/>`;

/** Pipes that join: stretches of [path, flow that moves it, whose colour it takes]. Outlines go
 * first and lights last, so tees and corners are one piece and each stretch has its own colour. */
function pipes(stretches, w = 24) {
  const line = (d, stroke, width, extra = "") =>
    `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="round" ${extra}/>`;
  return (
    stretches.map(([d]) => line(d, "#0c1a23", w + 5)).join("") +
    stretches.map(([d, flow, side]) => line(d, IDLE, w, `class="pipe" data-pipe="${flow}" data-side="${side}"`)).join("") +
    stretches.map(([d]) => line(d, "#fff", w * 0.26, `opacity=".22" transform="translate(-${(w * 0.17).toFixed(1)} -${(w * 0.2).toFixed(1)})"`)).join("")
  );
}

const flangeV = (x, y, h = 42, w = 9) => `<rect x="${x - w / 2}" y="${y - h / 2}" width="${w}" height="${h}" rx="2" fill="url(#flange)" stroke="#3a5260"/>`;
const flangeH = (x, y, w = 42, h = 9) => `<rect x="${x - w / 2}" y="${y - h / 2}" width="${w}" height="${h}" rx="2" fill="#b4c4ca" stroke="#3a5260"/>`;

/** Box in oblique projection: front face at (x, y), depth to the right and up. */
function block(x, y, w, h, dx, dy) {
  return (
    `<path d="M${x} ${y}h${w}l${dx} ${-dy}h${-w}z" fill="url(#top)" stroke="#7f98a4" stroke-width="1.2"/>` +
    `<path d="M${x + w} ${y}l${dx} ${-dy}v${h}l${-dx} ${dy}z" fill="#22384a" stroke="#6b8593" stroke-width="1.2"/>` +
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="url(#front)" stroke="#7f98a4" stroke-width="1.2"/>`
  );
}

/** Horizontal cylinder from x0 to x1: the right end faces the viewer. */
function cylinder(x0, x1, y, r, fill, face, k = 0.3) {
  const e = r * k;
  return (
    `<path d="M${x0} ${y - r}H${x1}V${y + r}H${x0}A${e} ${r} 0 0 1 ${x0} ${y - r}Z" fill="url(#${fill})" stroke="#243c49" stroke-width="1.6"/>` +
    `<ellipse cx="${x1}" cy="${y}" rx="${e}" ry="${r}" fill="${face}" stroke="#a9bcc4" stroke-width="1.6"/>`
  );
}

function boltRing(x, y, rx, ry, n) {
  let s = "";
  for (let i = 0; i < n; i++) {
    const a = (i / n) * 2 * Math.PI;
    s += `<circle cx="${(x + rx * Math.cos(a)).toFixed(1)}" cy="${(y + ry * Math.sin(a)).toFixed(1)}" r="3" fill="#dfe8ea" stroke="#3a5260"/>`;
  }
  return s;
}

function exchanger(steam) {
  const [y, r] = [400, 104];
  let s = `<ellipse cx="1190" cy="668" rx="350" ry="14" fill="#04121b" opacity=".5"/>`;
  for (const x of [1030, 1320]) {
    s += block(x - 46, 634, 92, 16, 44, 28);
    s += `<path d="M${x - 34} 470H${x + 34}L${x + 26} 634H${x - 26}Z" fill="url(#front)" stroke="#7f98a4" stroke-width="1.4"/>` +
      `<path d="M${x + 34} 470l26 -16v150l-34 30z" fill="#22384a" stroke="#6b8593" stroke-width="1.2"/>`;
  }
  // left head, shell, right head
  s += `<path d="M912 ${y - r + 8}H884Q806 ${y - r + 14} 806 ${y}T884 ${y + r - 8}H912Z" fill="url(#head)" stroke="#243c49" stroke-width="1.8"/>`;
  s += cylinder(912, 928, y, r + 16, "flange", "#7d95a0", 0.26) + cylinder(934, 950, y, r + 16, "flange", "#7d95a0", 0.26);
  s += cylinder(950, 1412, y, r, "shell", "#6d8592", 0.26);
  for (const x of [985, 1378]) s += `<path d="M${x} ${y - r}a27 ${r} 0 0 1 0 ${2 * r}" fill="none" stroke="#e6eef0" stroke-width="2" opacity=".5"/>`;
  // window on the tubes
  s += `<rect x="1016" y="330" width="326" height="138" rx="12" fill="${steam ? "#3a2c1f" : "#2c2623"}" stroke="#d2b173" stroke-width="5"/>`;
  s += `<rect data-shell="" x="1019" y="333" width="320" height="132" rx="9" fill="${steam ? "#e09a4a" : "#d0573a"}" opacity="0"/>`;
  for (let i = 0; i < 8; i++) {
    const ty = 345 + i * 15.6;
    s += `<path d="M1020 ${ty}H1338" stroke="#0f2029" stroke-width="10"/><path d="M1020 ${ty}H1338.01" stroke="${IDLE}" class="tube" stroke-width="7"/><path d="M1020 ${ty - 1.8}H1338" stroke="#fff" opacity=".4" stroke-width="1.6"/>` +
      `<path class="stream water thin" data-flow="water" d="M1024 ${ty}H1336"/>`;
  }
  for (const [x, up] of [[1076, 1], [1146, 0], [1216, 1], [1286, 0]]) s += `<rect x="${x}" y="${up ? 333 : 358}" width="6" height="107" fill="#94aab4" stroke="#2c4350"/>`;
  s += cylinder(1412, 1428, y, r + 16, "flange", "#7d95a0", 0.26) + cylinder(1434, 1450, y, r + 16, "flange", "#8fa5ae", 0.26) + boltRing(1450, y, (r + 7) * 0.26, r + 7, 14);
  s += `<path d="M1450 ${y - r + 8}H1470Q1548 ${y - r + 14} 1548 ${y}T1470 ${y + r - 8}H1450A25 ${r - 8} 0 0 1 1450 ${y - r + 8}Z" fill="url(#head)" stroke="#243c49" stroke-width="1.8"/>`;
  s += `<path d="M1476 318q46 18 52 60" fill="none" stroke="#e6eef0" stroke-width="4" opacity=".35" stroke-linecap="round"/>`;
  return s;
}

/** Globe valve with a diaphragm actuator, in a vertical pipe at x. */
function controlValve(x, y, side, flow) {
  const a = side * 44;
  return (
    `<g>${flangeH(x, y - 34)}${flangeH(x, y + 34)}` +
    `<path d="M${x - 24} ${y - 29}H${x + 24}L${x + 7} ${y}L${x + 24} ${y + 29}H${x - 24}L${x - 7} ${y}Z" fill="url(#flange)" stroke="#2f4653" stroke-width="2"/>` +
    `<path data-valve="${flow}" d="M${x - 24} ${y - 29}H${x + 24}L${x + 7} ${y}L${x + 24} ${y + 29}H${x - 24}L${x - 7} ${y}Z" fill="#e39a45" opacity="0"/>` +
    `<path d="M${x} ${y}h${a}" stroke="#d6e1e4" stroke-width="7"/><path d="M${x + side * 14} ${y - 13}h${side * 18}v26h${-side * 18}z" fill="#6f8896" stroke="#2f4653"/>` +
    `<path d="M${x + a} ${y - 34}a${side * 26} 34 0 0 ${side > 0 ? 1 : 0} 0 68z" fill="url(#motor)" stroke="#2f4653" stroke-width="2"/>` +
    `<rect x="${x + a - 4}" y="${y - 37}" width="8" height="74" rx="2" fill="#d9e3e6" stroke="#3a5260"/></g>`
  );
}

const VANE = "M5 -11C10 -20 8 -30 1 -38L7 -39C16 -30 17 -19 11 -9Z";

/** End suction pump on its base: suction at the left, discharge up, motor at the right. */
function pumpUnit(key) {
  const x = PUMP_X[key];
  const y = 560;
  let s = `<ellipse cx="${x + 130}" cy="680" rx="190" ry="11" fill="#04121b" opacity=".5"/>` + block(x - 62, 646, 324, 18, 60, 38);
  s += `<path d="M${x + 112} 604h26l8 36h-42zM${x + 214} 604h26l8 36h-42z" fill="url(#front)" stroke="#6b8593"/>`;
  // motor
  s += cylinder(x + 104, x + 232, y, 46, "motor", "#46616f", 0.28);
  for (let i = 0; i < 9; i++) s += `<path d="M${x + 118 + i * 12} ${y - 45}V${y + 45}" stroke="#17303d" stroke-width="2.4" opacity=".55"/>`;
  s += cylinder(x + 232, x + 246, y, 40, "motor", "#2c4757", 0.28);
  for (const q of [0.35, 0.7]) s += `<ellipse cx="${x + 246}" cy="${y}" rx="${40 * 0.28 * q}" ry="${40 * q}" fill="none" stroke="#8fa7b2" stroke-width="1.6"/>`;
  s += block(x + 146, y - 66, 42, 20, 14, 9);
  s += `<circle data-light="${key}" cx="${x + 167}" cy="${y - 56}" r="5.5" fill="#51697a" stroke="#0f2430" stroke-width="1.4"/>`;
  s += `<rect x="${x + 144}" y="${y - 12}" width="42" height="20" rx="2" fill="#d6e1e4" stroke="#48616f"/><path d="M${x + 150} ${y - 6}h30M${x + 150} ${y + 1}h22" stroke="#7d95a0" stroke-width="2"/>`;
  // coupling guard and bearing bracket
  s += cylinder(x + 44, x + 104, y, 17, "shell", "#7d95a0") + cylinder(x + 62, x + 94, y, 25, "guard", "#b06c28");
  // casing, extruded to the back
  s += `<path d="M${x - 18} 640l8 -40h30l10 40z" fill="url(#front)" stroke="#6b8593"/>`;
  s += `<circle cx="${x + 16}" cy="${y - 10}" r="58" fill="#2c4452" stroke="#6b8593" stroke-width="1.6"/>`;
  s += `<path d="M${x - 17} ${y - 40}V488h34V${y - 40}z" fill="url(#volute)" stroke="#3a5260" stroke-width="1.6"/>` + flangeH(x, 486, 50, 11);
  s += `<circle cx="${x}" cy="${y}" r="58" fill="url(#volute)" stroke="#d6e1e4" stroke-width="2.4"/>` + boltRing(x, y, 51, 51, 10);
  s += `<circle cx="${x}" cy="${y}" r="43" fill="url(#eye)" stroke="#a9bcc4" stroke-width="2.4"/><g class="wheel" data-pump="${key}"><circle cx="${x}" cy="${y}" r="40" fill="none"/>`;
  for (let i = 0; i < 9; i++) s += `<path transform="translate(${x} ${y}) rotate(${i * 40})" d="${VANE}" fill="#a9c3ce" stroke="#142a36"/>`;
  s += `<circle cx="${x}" cy="${y}" r="11" fill="url(#volute)" stroke="#dfe8ea" stroke-width="1.6"/></g>`;
  return s + flangeV(x - 62, y, 46, 10);
}

/** The whole drawing for one configuration. */
export function hxArt(config) {
  const m = medium(config);
  const steam = config.medium === "steam";
  const pumps = pumpsOf(config);
  const two = twoValves(config);
  let s = DEFS + '<g filter="url(#drop)">';
  // the primary return goes through the floor: this part is under the slab
  const [bx, floor, out] = [964, 638, 732];
  s += pipes([[`M${bx} 670V${out}H1842`, "primary", "back"]], 18);
  // floor slab
  s += `<path d="M40 690H1740L1852 610H152Z" fill="#132b39" stroke="#3b5868" stroke-width="1.4"/><path d="M40 690H1740v14H40zM1740 690l112 -80v14l-112 80z" fill="#0f2430" stroke="#3b5868" stroke-width="1.2"/>`;
  for (let i = 1; i < 9; i++) s += `<path d="M${40 + i * 189} 690l112 -80" stroke="#28485a" stroke-width="1"/>`;
  s += `<ellipse cx="${bx}" cy="642" rx="22" ry="9.5" fill="#8fa5ae" stroke="#2f4653" stroke-width="1.6"/><ellipse cx="${bx}" cy="642" rx="14" ry="6" fill="#0b1c26"/>`;
  s += pipes([[`M${bx} 490V${floor}`, "primary", "back"]], 18);

  // primary supply: the header, and one branch per valve
  const taps = two ? [[1060, "v1", -1], [1350, "v2", 1]] : [[1350, "v1", 1]];
  const branches = two
    ? [["M1842 60H1350", "primary", "supply"], ["M1350 60V292", "v2", "supply"], ["M1350 60H1060V292", "v1", "supply"]]
    : [["M1842 60H1350V292", "v1", "supply"]];
  s += pipes(branches);
  const streams = branches.map(([d, flow]) => stream(d, flow, "steam"));
  streams.push(stream(`M${bx} 500V${floor}`, "primary", "back"));
  streams.push(stream(`M${bx} 706V${out}H${steam ? `1206M1276 ${out}H` : ""}1842`, "primary", "back")); // not over the trap

  // water side: common header, one branch per pump, common header, tubes, building
  const drop = (k) => PUMP_X[k] - 62;
  const supply = "M1548 400H1840";
  if (pumps.length) {
    const [first, last] = [pumps[0], pumps[pumps.length - 1]];
    const tee = drop(first) - 54;
    const join = PUMP_X[last];
    const run = (k, gap = "") => `M${tee} 210${k === first ? "" : `H${drop(k) - 54}${gap}`}V560H${drop(k)}`;
    const discharge = (k) => `M${PUMP_X[k]} 484V300${k === last ? "" : `H${join}`}`;
    const [inlet, header] = [`M32 210H${tee}`, `M${join} 300H740V400H806`];
    s += pipes([...pumps.map((k) => [run(k), k, "ret"]), [inlet, "water", "ret"]]);
    s += pipes([...pumps.map((k) => [discharge(k), k, "ret"]), [header, "water", "ret"]]);
    // the second pump's suction passes behind the discharge header
    for (const k of pumps) streams.push(stream(run(k, `V282M${drop(k) - 54} 318`), k, "water"), stream(discharge(k), k, "water"));
    // over the heads: the water that enters and leaves the tubes
    for (const d of [inlet, header, "M806 400H1010", "M1348 400H1548", supply]) streams.push(stream(d, "water", "water"));
  } else s += pipes([["M32 210H740V400H806", "water", "ret"]]);
  s += pipes([[supply, "water", "supply-water"]]);

  s += exchanger(steam);
  for (const [x, flow, side] of taps) s += flangeH(x, 290, 56, 12) + controlValve(x, 162, side, flow);
  s += flangeV(22, 210, 40, 10) + flangeV(1848, 400, 40, 10);
  s += flangeH(bx, 508, 44, 11) + flangeV(810, 400, 50, 12) + flangeV(1546, 400, 50, 12);
  if (steam) s += block(1210, out - 16, 46, 32, 14, 9) + `<text x="1233" y="${out + 7}" class="note" text-anchor="middle">T</text>`;
  pumps.forEach((k) => {
    s += pumpUnit(k) + flangeH(PUMP_X[k], 410, 40, 8) + flangeH(PUMP_X[k], 366, 40, 8) +
      `<path d="M${PUMP_X[k] - 16} 406V370L${PUMP_X[k] + 16} 406V370Z" fill="url(#flange)" stroke="#2f4653" stroke-width="1.8"/>`;
  });
  s += streams.join("") + "</g>";
  s += text(1846, 34, m.in, "end") + text(1846, 772, m.out, "end") + text(70, 184, "FROM BUILDING") + text(1846, 446, "TO BUILDING", "end");
  s += text(1188, 566, "HEAT EXCHANGER", "middle");
  return s;
}
