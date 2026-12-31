/* Parts of an air handling unit added to the base artwork: straight return duct with its exhaust, return fan and the hot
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

/** The return duct of a unit with exhaust (spill) air: it runs straight to the discharge and the
 * return air drops to the mixing box through a tee. Takes the place of the elbow. */
const [EX, TOP, BOTTOM] = [48, 112, 250]; // discharge end and front face of the return duct
const TEE_L = 365;
const TEE_R = 500;
const rail = (x, y, w, h) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="url(#bright)" stroke="#8ba1ac" stroke-width="1.2"/>`;
const floorOf = (x0, x1) => poly([[x0, BOTTOM], [x1, BOTTOM], [x1 + DX, BOTTOM + DY], [x0 + DX, BOTTOM + DY]], "url(#neckShadow)", "#a8bbc3", 1.6);

const blades = [0, 1, 2, 3, 4].map((i) => 134 + i * 24);
const [FX, FT, FB] = [150, 116, 247]; // spill damper frame
const hub = (y, i) =>
  `<g transform="translate(${FX - 2} ${y + 3}) ${ROUND}"><rect x="-6" y="-6" width="12" height="12" rx="2" fill="url(#damperHub)" stroke="#526f7d" stroke-width=".8"/><circle r="4.2" fill="#3d5664" stroke="#e0e7e6" stroke-width="1.25"/></g>` +
  `<path data-crank="ea" data-cx="${FX - 2}" data-cy="${y + 3}" data-index="${i}" stroke="#b2c6cc" stroke-width="3.8" stroke-linecap="round" fill="none"/><circle data-pin="ea" data-index="${i}" r="3.2" fill="url(#damperHub)" stroke="#4a6572"/>`;
const bar = (points) => poly(points, "url(#damperFrame)", "#526f7d", 1.45);

const SPILL_DAMPER =
  '<g id="ea-damper-real">' +
  poly([[FX, FT], [FX + DX, FT + DY], [FX + DX, FB + DY], [FX, FB]], "#0b2533", "#a9c1ca", 2) +
  blades.map((y, i) => `<g data-louver="ea" data-x="${FX}" data-y="${y}" data-half="12.4" data-depth="110" data-index="${i}"></g>`).join("") +
  bar([[FX - 10, FT], [FX + 8, FT], [FX + 8, FB], [FX - 10, FB]]) +
  bar([[FX - 10 + DX, FT + DY], [FX + 8 + DX, FT + DY], [FX + 8 + DX, FB + DY], [FX - 10 + DX, FB + DY]]) +
  bar([[FX - 10, FT], [FX - 10 + DX, FT + DY], [FX - 10 + DX, FT + DY + 11], [FX - 10, FT + 11]]) +
  bar([[FX - 10, FB - 11], [FX - 10 + DX, FB - 11 + DY], [FX - 10 + DX, FB + DY], [FX - 10, FB]]) +
  blades.map(hub).join("") +
  '<path data-rod="ea" stroke="#263f4c" stroke-width="5.2" fill="none"/><path data-rod-hi="ea" stroke="#c0ced2" stroke-width="2.4" fill="none"/>' +
  "</g>";

/** Where the outdoor damper's actuator is drawn again for the spill damper. */
export const SPILL_ACTUATOR = `translate(${FX + 32} 198) ${ROUND}`;

export const RETURN_TEE =
  '<g data-part="exhaust">' +
  // drop to the mixing box
  poly([[TEE_L, BOTTOM], [TEE_L + DX, BOTTOM + DY], [TEE_L + DX, 380], [TEE_L, 428]], "#203d4d", "#a5b9c1", 1.6) +
  poly([[TEE_L + DX, BOTTOM + DY], [TEE_R + DX, BOTTOM + DY], [TEE_R + DX, 380], [TEE_L + DX, 380]], "url(#returnWall)", "#9db2ba", 1.6) +
  poly([[TEE_R, BOTTOM], [TEE_R + DX, BOTTOM + DY], [TEE_R + DX, 380], [TEE_R, 428]], "url(#neckShadow)", "#a8bbc3", 1.6) +
  // straight duct
  poly([[EX + DX, TOP + DY], [1315, TOP + DY], [1315, BOTTOM + DY], [EX + DX, BOTTOM + DY]], "url(#returnWall)", "#9db2ba", 1.6) +
  poly([[EX + DX, TOP + DY], [1315, TOP + DY], [1315, BOTTOM + DY], [EX + DX, BOTTOM + DY]], "url(#micro)", "none", 0) +
  floorOf(EX, TEE_L) + floorOf(TEE_R, 1245) +
  poly([[EX, TOP], [1245, TOP], [1315, TOP + DY], [EX + DX, TOP + DY]], "url(#roof3)", "#d2ddde", 2) +
  // discharge opening
  poly([[EX, TOP], [EX + DX, TOP + DY], [EX + DX, BOTTOM + DY], [EX, BOTTOM]], "url(#returnMouth)", "#b4c8ce", 2.4) +
  `<path d="M${EX + 80} 83H1304" stroke="#d5dfe1" stroke-width="1.5" opacity=".7"/><path d="M280 65V201" stroke="#405d69" stroke-width="1.2"/><path d="M282 65V201" stroke="#aebfc4" stroke-width="1.2" opacity=".8"/>` +
  SPILL_DAMPER +
  rail(EX, TOP, 1245 - EX, 14) + rail(EX, BOTTOM, TEE_L + 14 - EX, 9) + rail(TEE_R, BOTTOM, 1245 - TEE_R, 9) +
  rail(TEE_L, BOTTOM + 9, 14, 169) + rail(TEE_R, BOTTOM + 9, 9, 169) +
  rib(EX, 108, 254) + rib(300, 108, 254) +
  '<path class="air" data-air="ea" d="M552 184H66" marker-end="url(#arrow)"/></g>';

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
  '<path class="air" data-air="main" data-stream="after" d="M1110 502Q1182 502 1200 418H1268"/><path class="air" data-air="main" data-stream="hot" d="M1378 418H1490" marker-end="url(#arrow)"/>' +
  '<path class="air" data-air="main" data-stream="after" d="M1110 502Q1182 502 1200 548H1268"/><path class="air" data-air="main" data-stream="cold" d="M1378 548H1490" marker-end="url(#arrow)"/></g>';

/** Fan section of the return duct: deeper than the duct, so its fan has a real size, and carried
 * by posts on the unit below. The fan itself is the supply fan's artwork, facing the other way. */
const [RF0, RF1, RFB] = [860, 1115, 334]; // on two joints of the duct; bottom of the front face
const post = (x) =>
  rail(x - 5, RFB - 20, 10, 128).replace("url(#bright)", "url(#ahuSupportSteel)") +
  poly([[x - 17, 441], [x + 17, 441], [x + 17, 447], [x - 17, 447]], "url(#metal3)", "#8ba1ac", 1);

export const RETURN_FAN_SECTION =
  '<g data-part="return-fan-section">' +
  post(RF0 + 45) + post(RF1 + 15) +
  poly([[RF0 + 4, 126], [RF1 - 4, 126], [RF1 - 4, RFB + DY], [RF0 + 4, RFB + DY]], "url(#returnWall)", "none", 0) +
  poly([[RF0 + 4, 126], [RF1 - 4, 126], [RF1 - 4, RFB + DY], [RF0 + 4, RFB + DY]], "url(#micro)", "none", 0) +
  // step down from the duct, floor and outer end
  poly([[RF0, BOTTOM], [RF0 + DX, BOTTOM + DY], [RF0 + DX, RFB + DY], [RF0, RFB]], "url(#side3)", "#a0b5be") +
  poly([[RF0, RFB], [RF1, RFB], [RF1 + DX, RFB + DY], [RF0 + DX, RFB + DY]], "url(#floor3)", "#b8c6cc") +
  poly([[RF1, BOTTOM + 5], [RF1 + DX, BOTTOM + 5 + DY], [RF1 + DX, RFB + DY], [RF1, RFB]], "url(#side3)", "#a0b5be") +
  "</g>";

export const RETURN_FAN = `translate(1002 224) ${ROUND} scale(-.72 .72)`;

/** Front frame of the fan section, over the fan. */
export const RETURN_FAN_FRAME =
  rail(RF0, RFB - 4, RF1 - RF0, 12) + rib(RF0, 108, RFB + 8) + rib(RF1, 108, RFB + 8);

export const PREHEAT_AFTER_FILTER = "translate(395 -84) scale(1 1.149)";
