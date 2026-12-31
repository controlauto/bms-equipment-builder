// The isometric card's state model: what it may claim from which states.
import test from "node:test";
import assert from "node:assert/strict";

globalThis.HTMLElement = class {};
globalThis.customElements = { get: () => undefined, define() {} };
const { ahuModel, louver } = await import(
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
  assert.deepEqual(m.flow, { main: true, oa: true, ra: true });
  assert.equal(m.economizer, true);
  assert.deepEqual([m.active, m.manual, m.missing], [[], [], []]);
});

test("a command alone never shows the fan running or air moving", () => {
  for (const proof of ["off", "unavailable"]) {
    const m = model({ "b.proof": st(proof) });
    assert.notEqual(m.values.fan.text, "RUNNING");
    assert.deepEqual(m.flow, { main: false, oa: false, ra: false });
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
