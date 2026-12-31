/* Parts of an air handling unit added to the base artwork: exhaust duct, return fan and the hot
 * and cold decks. Static SVG markup in the coordinates of ahu-isometric-art.js (inside its
 * stretched group), so a circle needs ROUND to stay round. */
const DX = 70.4; // depth of the casing: right and up
const DY = -48.4;
const ROUND = "scale(.76923 1)";

const poly = (points, fill, stroke, width = 1.4) =>
  `<polygon points="${points.map((p) => p.map((v) => +v.toFixed(1)).join(",")).join(" ")}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`;

/** Flanged frame around the duct at x. */
function rib(x, y0, y1) {
  let s = poly([[x - 4, y0], [x + 4, y0], [x + 4 + DX, y0 + DY], [x - 4 + DX, y0 + DY]], "url(#bright)", "#8da4af", 1);
  s += poly([[x - 4, y0], [x + 4, y0], [x + 4, y1], [x - 4, y1]], "url(#bright)", "#778e98", 1);
  s += poly([[x - 4, y1 - 6], [x + 4, y1 - 6], [x + 4 + DX, y1 - 6 + DY], [x - 4 + DX, y1 - 6 + DY]], "url(#bright)", "#8397a0", 1);
  for (let y = y0 + 14; y < y1 - 6; y += 22) s += `<use href="#r1_8_n" x="${x}" y="${y}"/>`;
  return s;
}

/** Open-sided rectangular duct from x0 to x1, front face y0 to y1. */
function duct(x0, x1, y0, y1, ribs = []) {
  return (
    poly([[x0 + DX, y0 + DY], [x1 + DX, y0 + DY], [x1 + DX, y1 + DY], [x0 + DX, y1 + DY]], "url(#back3)", "#7d939d") +
    poly([[x0, y1], [x1, y1], [x1 + DX, y1 + DY], [x0 + DX, y1 + DY]], "url(#floor3)", "#b8c6cc") +
    poly([[x0, y0], [x1, y0], [x1 + DX, y0 + DY], [x0 + DX, y0 + DY]], "url(#roof3)", "#c3d3d9", 1.6) +
    poly([[x0, y0 - 4], [x1, y0 - 4], [x1, y0 + 5], [x0, y0 + 5]], "url(#bright)", "#899ca5", 1) +
    poly([[x0, y1 - 4], [x1, y1 - 4], [x1, y1 + 8], [x0, y1 + 8]], "url(#bright)", "#8498a4", 1) +
    ribs.map((x) => rib(x, y0, y1)).join("")
  );
}

/** Finned coil across the duct at x, with its two headers and pipes going down to y = pipe. */
function coil(kind, x, y0, y1, pipe) {
  const c = kind === "heat" ? ["url(#finheat)", "#e4a063", "#f6d3ae", "#5a3520"] : ["url(#fincool)", "#76b0c2", "#b1d9de", "#395866"];
  let s = `<g data-coil="${kind}">`;
  s += poly([[x + 11, y0 - 3], [x + 11 + DX, y0 - 3 + DY], [x + 11 + DX, y1 + 3 + DY], [x + 11, y1 + 3]], c[3], "#829ca6", 1);
  s += poly([[x, y0], [x + DX, y0 + DY], [x + DX, y1 + DY], [x, y1]], c[0], "#c1d2d6", 3);
  for (let i = 1; i < 18; i++) {
    const f = i / 18;
    s += `<path d="M${(x + DX * f).toFixed(1)} ${(y0 + DY * f + 2).toFixed(1)}v${y1 - y0 - 4}" stroke="${i % 3 ? c[2] : c[3]}" stroke-width=".8" opacity=".6"/>`;
  }
  s += `<path d="M${x} ${y0}V${y1}" stroke="url(#bright)" stroke-width="8"/><path d="M${x} ${y0}l${DX} ${DY}" stroke="#b9c6ca" stroke-width="3"/>`;
  for (const [dx, w] of [[-6, 9], [14, 6]]) {
    const d = `M${x + dx} ${y0 + 14}V${pipe + (dx < 0 ? 0 : 12)}h-44`;
    s += `<path d="${d}" fill="none" stroke="#152833" stroke-width="${w + 3}" stroke-linejoin="round" stroke-linecap="round"/><path d="${d}" fill="none" stroke="${c[1]}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/>`;
  }
  return s + "</g>";
}

/** Exhaust air leaving the return duct, with its damper. Drawn behind the return elbow. */
export const EXHAUST =
  '<g data-part="exhaust">' +
  duct(48, 440, 128, 236, [48, 200, 330]) +
  '<g id="ea-damper-real">' +
  poly([[128, 128], [138, 128], [138 + DX, 128 + DY], [128 + DX, 128 + DY]], "url(#damperFrame)", "#526f7d") +
  poly([[128, 226], [138, 226], [138 + DX, 226 + DY], [128 + DX, 226 + DY]], "url(#damperFrame)", "#526f7d") +
  [0, 1, 2, 3, 4].map((i) => `<g data-louver="ea" data-x="133" data-y="${142 + i * 19}" data-half="9.8" data-depth="110" data-index="${i}"></g>`).join("") +
  poly([[128, 128], [138, 128], [138, 236], [128, 236]], "url(#damperFrame)", "#526f7d") +
  "</g>" +
  '<path class="air" data-air="ea" d="M430 168H62" marker-end="url(#arrow)"/></g>';

/** Hot deck above the cold deck, after the supply fan. */
export const DECKS =
  '<g data-part="decks">' +
  poly([[1195, 629], [1452, 629], [1452, 639], [1195, 639]], "url(#ahuSupportSteel)", "#9ab0bb", 1.3) +
  '<use href="#ahuLegShort_n" x="1330" y="660"/><use href="#ahuLegShort_n" x="1432" y="660"/>' +
  poly([[1195, 389], [1195 + DX, 389 + DY], [1195 + DX, 620 + DY], [1195, 620]], "url(#side3)", "#a0b5be") +
  duct(1195, 1452, 518, 620, [1452]) +
  coil("cool", 1290, 526, 612, 652) +
  duct(1195, 1452, 389, 492, [1452]) +
  coil("heat", 1290, 398, 484, 505) +
  rib(1195, 389, 620) +
  '<path class="air" data-air="main" d="M1110 502Q1182 502 1200 418H1268M1378 418H1490" marker-end="url(#arrow)"/>' +
  '<path class="air" data-air="main" d="M1110 502Q1182 502 1200 548H1268M1378 548H1490" marker-end="url(#arrow)"/></g>';

/** Return fan inside the return duct: the supply fan's artwork, smaller and facing the other way. */
export const RETURN_FAN = `translate(900 176) ${ROUND} scale(-.46 .46)`;

export const PREHEAT_AFTER_FILTER = "translate(395 -84) scale(1 1.149)";
