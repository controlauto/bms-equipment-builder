// The isometric card's state model: what it may claim from which states.
import test from "node:test";
import assert from "node:assert/strict";

globalThis.HTMLElement = class {};
globalThis.customElements = { get: () => undefined, define() {} };
const { ahuModel, airColor, hxModel, louver, waterColors } = await import(
  "../../custom_components/bms_equipment_builder/frontend/pid-cards.js"
);

const st = (state, attributes = {}) => ({ state: String(state), attributes });
const F = { unit_of_measurement: "°F" };
const CONFIG = {
  entities: { supply: "s.sat", sp: "s.sp", oa: "s.oa", ra: "s.ra", heat: "s.heat", proof: "b.proof", command: "b.cmd", status: "s.status", economizer: "b.econ", offline: "b.offline" },
  modes: { oa: "m.oa", fan: "m.fan" },
  alarms: [{ entity: "b.freeze", label: "Freeze trip" }, { entity: "b.ct", label: "CT alarm" }],
};
const STATES = {
  "s.sat": st(55.2, F), "s.sp": st(55, F), "s.oa": st(80), "s.ra": st(20), "s.heat": st(0),
  "b.proof": st("on"), "b.cmd": st("on"), "s.status": st("RUNNING", { level: "ok" }),
  "b.econ": st("on"), "b.offline": st("off"), "m.oa": st("auto"), "m.fan": st("auto"),
  "b.freeze": st("off"), "b.ct": st("off"),
};
const model = (over = {}, config = CONFIG) => ahuModel(config, { ...STATES, ...over });

test("running unit", () => {
  const m = model();
  assert.deepEqual(m.status, ["RUNNING", "ok"]);
  assert.equal(m.values.supply.text, "55.2 °F");
  assert.equal(m.values.supply.note, "SP 55.0 °F");
  assert.deepEqual(m.flow, { main: true, oa: true, ra: true, ea: false });
  assert.equal(m.economizer, true);
  assert.deepEqual([m.active, m.manual, m.missing], [[], [], []]);
});

test("a command alone never shows the fan running or air moving", () => {
  for (const proof of ["off", "unavailable"]) {
    const m = model({ "b.proof": st(proof) });
    assert.notEqual(m.values.fan.text, "RUNNING");
    assert.deepEqual(m.flow, { main: false, oa: false, ra: false, ea: false });
  }
});

test("missing values are dashes, not zeros, and are named", () => {
  const m = model({ "s.sat": st("unavailable"), "s.oa": st("unknown") });
  assert.equal(m.values.supply.text, "—");
  assert.equal(m.percent.oa, null);
  assert.deepEqual(m.missing, ["supply air", "outdoor damper"]);
  assert.equal(model({ "s.heat": st(0) }).values.heat.text, "0 %");
});

test("a failed thermistor is not a temperature", () => {
  assert.equal(model({ "s.sat": st(-40, F) }).values.supply.text, "—");
  assert.equal(model({ "s.sat": st(302, F) }).values.supply.text, "—");
});

test("active alarms are named", () => {
  const m = model({ "b.freeze": st("on"), "b.ct": st("on") });
  assert.deepEqual(m.active, ["Freeze trip", "CT alarm"]);
  assert.equal(m.status[1], "bad");
});

test("outputs not in Auto show the output's value and are flagged", () => {
  const m = model({ "m.oa": st("manual", { value: 35 }), "m.fan": st("hand") });
  assert.equal(m.values.oa.text, "35 %");
  assert.equal(m.values.oa.warn, true);
  assert.match(m.values.fan.note, /HAND/);
  assert.deepEqual(m.manual, ["oa", "fan"]);
  assert.equal(model({ "m.oa": st("off") }).values.oa.text, "0 %");
  assert.equal(model({ "m.oa": st("unavailable") }).values.oa.text, "—");
});

test("the machine's own status is shown as it is", () => {
  const off = { "b.proof": st("off"), "b.cmd": st("off") };
  assert.deepEqual(model({ ...off, "s.status": st("UNOCCUPIED", { level: "idle" }) }).status, ["UNOCCUPIED", ""]);
  const own = { ...CONFIG, entities: { ...CONFIG.entities, status: undefined } };
  assert.deepEqual(model(off, own).status, ["STOPPED", ""]);
  assert.deepEqual(model({ "b.proof": st("off") }, own).status, ["NOT PROVEN", "warn"]);
});

test("controller offline suppresses every value", () => {
  const m = model({ "b.offline": st("on"), "b.freeze": st("on") });
  assert.deepEqual(m.status, ["CONTROLLER OFFLINE", "bad"]);
  assert.equal(m.values.supply.text, "—");
  assert.equal(m.flow.main, false);
  assert.deepEqual(m.active, []);
});

test("damper blades turn with the position", () => {
  const closed = louver("oa", 125, 436, 11.6, 110, 0);
  const open = louver("oa", 125, 436, 11.6, 110, 100);
  assert.equal(closed.faces.length, 8);
  assert.notEqual(closed.nose, open.nose);
  assert.ok(!JSON.stringify(open).includes("NaN"));
});

const HX = {
  entities: { supply: "h.s", ret: "h.r", valve: "h.v", aProof: "h.a", bProof: "h.b", aCommand: "h.ac", lead: "h.lead" },
};
const HX_STATES = {
  "h.s": st(140, F), "h.r": st(130, F), "h.v": st(40), "h.a": st("0"), "h.b": st("1"), "h.ac": st("on"), "h.lead": st("2"),
};
const hx = (over = {}, config = HX) => hxModel(config, { ...HX_STATES, ...over });

test("heat exchanger: only the proven pump moves water", () => {
  const m = hx();
  assert.deepEqual(m.pumps, { a: false, b: true });
  assert.equal(m.values.a.text, "NOT PROVEN");
  assert.equal(m.values.b.text, "RUNNING");
  assert.deepEqual([m.flow.water, m.flow.a, m.flow.b, m.flow.primary], [true, false, true, true]);
  assert.equal(m.delta, "ΔT 10.0 °F");
  const off = hx({ "h.b": st("unavailable"), "h.v": st("unknown") });
  assert.deepEqual([off.flow.water, off.flow.primary], [false, false]);
  assert.deepEqual(off.missing, ["control valve", "pump b proof"]);
});

test("heat exchanger: the lead pump is named only when the value is clear", () => {
  assert.equal(hx().values.b.note, "LEAD");
  const one = hx({ "h.lead": st("1") });
  assert.deepEqual([one.values.a.note, one.values.b.note], ["", ""]);
  assert.equal(hx({ "h.lead": st("1.0", { min: 1 }) }).values.a.note, "LEAD");
});

test("heat exchanger: with two valves each branch follows its own", () => {
  const config = { entities: { ...HX.entities, valve1: "h.v1", valve2: "h.v2" } };
  const m = hx({ "h.v1": st(30), "h.v2": st(0) }, config);
  assert.deepEqual([m.flow.v1, m.flow.v2, m.flow.primary], [true, false, true]);
  assert.equal(m.values.valve2.text, "0 %");
});

test("exhaust air needs its damper and a proven fan", () => {
  const config = { ...CONFIG, entities: { ...CONFIG.entities, ea: "s.ea", rfProof: "b.rf" } };
  assert.equal(model({ "s.ea": st(35), "b.rf": st("on") }, config).flow.ea, true);
  assert.equal(model({ "s.ea": st(0), "b.rf": st("on") }, config).flow.ea, false);
  assert.equal(model({ "s.ea": st(35), "b.rf": st("off"), "b.proof": st("off") }, config).flow.ea, false);
});

test("heat exchanger: the water path is complete for any set of pumps", async () => {
  const { hxArt } = await import("../../custom_components/bms_equipment_builder/frontend/hx-isometric.js");
  for (const pumps of [["a"], ["b"], ["a", "b"]]) {
    const entities = Object.fromEntries(pumps.map((k) => [k + "Proof", "b." + k]));
    const art = hxArt({ medium: "steam", entities });
    const all = [...art.matchAll(/<path class="stream[^"]*" data-flow="(\w+)" d="([^"]+)"/g)].map((m) => [m[1], m[2], m.index]);
    const water = all.filter(([flow]) => flow === "water").map(([, d]) => d);
    for (const start of ["M32 210", "M806 400", "M1348 400", "M1548 400"])
      assert.ok(water.some((d) => d.startsWith(start)), pumps + " " + start);
    assert.ok(water.some((d) => d.endsWith("H740V400H806")), "header to the exchanger");
    for (const k of pumps) assert.equal(all.filter(([flow]) => flow === k).length, 2, "suction and discharge of " + k);
    // nothing is drawn over the pipes' streams
    const pipes = all.filter(([, d]) => !d.startsWith("M1024"));
    const last = art.lastIndexOf('stroke-linejoin="round"');
    assert.ok(pipes.every(([, , at]) => at > last));
  }
});

test("water is blue from the building, red to it, and red only when it was heated", () => {
  const { ret, supply } = waterColors({ ret: 140, supply: 160 });
  assert.notEqual(ret, supply);
  assert.equal(waterColors({ ret: 160, supply: 159 }).supply, ret, "not heated");
  const none = waterColors({ ret: null, supply: null });
  assert.ok(![ret, supply].includes(none.ret) && none.ret === none.supply, "no temperature, no colour");
});

test("air colour follows the temperature, and an unknown one is neutral", () => {
  assert.notEqual(airColor(30), airColor(90));
  assert.equal(airColor(-60), airColor(20), "below the scale");
  assert.equal(airColor(null), airColor(undefined));
  assert.match(airColor(61.3), /^#[0-9a-f]{6}$/);
});
