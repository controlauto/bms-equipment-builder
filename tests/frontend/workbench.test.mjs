// The workbench's logic: what is missing, what is found, what counts as a change, and undo.
import test from "node:test";
import assert from "node:assert/strict";

const W = await import("../../custom_components/bms_equipment_builder/frontend/workbench.js");

const T = {
  id: "t", family: "air_handling_unit",
  points: [
    { tag: "SAT", label: "Supply air temperature", data_type: "analog", engineering_unit: "°F", role: "feedback" },
    { tag: "FAN", label: "Fan proof", data_type: "binary", engineering_unit: null, role: "feedback" },
    { tag: "FREEZE", label: "Freeze trip", data_type: "binary", engineering_unit: null, role: "safety_feedback" },
  ],
  tests: [{ id: "T1" }],
};
const STATES = {
  "sensor.u1_sat": { state: "61.236", attributes: { friendly_name: "Unit 1 Supply Temp", unit_of_measurement: "°F" } },
  "sensor.u2_sat": { state: "50", attributes: { friendly_name: "Unit 2 Supply Temp", unit_of_measurement: "°F" } },
  "sensor.u1_oa": { state: "20", attributes: { friendly_name: "Unit 1 Supply Damper", unit_of_measurement: "%" } },
  "binary_sensor.u1_fan": { state: "unavailable", attributes: {} },
};
const draft = (bindings = {}, more = {}) => ({ id: "u1", name: "Unit 1", template_id: "t", revision: 1, bindings, checks: {}, ...more });
const on = (entity_id, unit_verified = false) => ({ entity_id, unit_verified, settings: {}, notes: "" });

test("each point has one honest state", () => {
  const st = (d, i = 0) => W.pointState(T.points[i], d, STATES);
  assert.equal(st(draft()), "missing");
  assert.equal(st(draft({ SAT: on("sensor.u1_sat") })), "review");
  assert.equal(st(draft({ SAT: on("sensor.u1_sat", true) })), "ok");
  assert.equal(st(draft({ SAT: on("sensor.gone", true) })), "offline");
  assert.equal(st(draft({ FAN: on("binary_sensor.u1_fan") }), 1), "offline");
  assert.equal(st(draft({}, { not_applicable: { FREEZE: "Not installed" } }), 2), "na");
});

test("a value that is not there is never shown as a number", () => {
  assert.equal(W.liveText(STATES, "sensor.u1_sat"), "61.24 °F");
  assert.equal(W.liveText(STATES, "sensor.none"), "Unavailable");
  assert.equal(W.liveText(STATES, "binary_sensor.u1_fan"), "Unavailable");
  assert.equal(W.liveText({ "s.a": { state: "", attributes: {} } }, "s.a"), "");
});

test("looking at a point is not a change; connecting it is", () => {
  const base = W.signature(draft());
  assert.equal(W.signature(draft({ SAT: on("") })), base);
  assert.notEqual(W.signature(draft({ SAT: on("sensor.u1_sat") })), base);
});

test("undo and redo, with typing as one step", () => {
  const h = new W.History(), d = draft();
  h.reset(d);
  for (const name of ["Unit 1a", "Unit 1ab", "Unit 1abc"]) { d.name = name; h.track(d, "name"); }
  d.location = "Roof"; h.track(d, "location");
  assert.equal(h.past.length, 2);
  assert.equal(h.undo().location, undefined);
  assert.equal(h.undo().name, "Unit 1");
  assert.equal(h.undo(), null);
  assert.equal(h.redo().name, "Unit 1abc");
  const again = JSON.parse(h.now); again.name = "Other"; h.track(again);
  assert.equal(h.redo(), null);
});

test("the picker offers the right kind, the right unit and this equipment first", () => {
  const found = W.searchEntities(STATES, T.points[0], "supply", { near: "Unit 1 u1" });
  assert.deepEqual(found.map(e => e.entity_id), ["sensor.u1_sat", "sensor.u2_sat", "sensor.u1_oa"]);
  assert.equal(found[2].unitOk, false);
  assert.ok(W.searchEntities(STATES, T.points[1], "u1").every(e => e.entity_id.startsWith("binary_sensor.")));
  assert.deepEqual(W.searchEntities(STATES, T.points[0], "supply", { used: ["sensor.u1_sat"], near: "" }).map(e => e.entity_id).includes("sensor.u1_sat"), false);
  assert.equal(W.searchEntities(STATES, T.points[0], "", { near: "" }).length, 0);
});

test("next steps follow the work and never skip an unsaved record", () => {
  const first = (d, o) => W.nextSteps(d, T, { states: STATES, ...o }).find(s => !s.done)?.id;
  assert.equal(first(draft({}, { name: "" })), "name");
  assert.equal(first(draft()), "points");
  const all = { SAT: on("sensor.u1_sat", true), FAN: on("sensor.u1_sat"), FREEZE: on("sensor.u1_sat") };
  assert.equal(first(draft(all), { dirty: true }), "save");
  assert.equal(first(draft(all)), "checks");
  const passed = draft(all, { checks: { T1: { result: "pass" } } });
  assert.equal(first(passed), "dashboard");
  assert.equal(first(passed, { dashboard: true }), undefined);
  const steps = W.nextSteps(draft({ SAT: on("sensor.u1_sat", true) }), T, { states: STATES });
  assert.equal(steps.find(s => s.id === "safety").detail, "FREEZE");
});

const item = (id, name, more = {}) => ({ id, name, template_id: "t", location: "", bindings: {}, readiness: { mapped: 1, total: 1 }, ...more });

test("the worst problem of an equipment is the one shown", () => {
  const s = more => W.equipmentStatus(item("a", "A", more));
  assert.deepEqual(s({}), { level: "ok", text: "Ready" });
  assert.equal(s({ readiness: { mapped: 0, total: 2 } }).text, "2 points missing");
  assert.equal(s({ readiness: { mapped: 1, total: 2, health: { offline: 1 } } }).text, "1 point without data");
  assert.equal(s({ readiness: { mapped: 1, total: 1, health: { offline: 1 } }, insights: { counts: { critical: 2 } } }).text, "2 problems");
});

test("tree and quick find", () => {
  const items = [item("a10", "AHU-10"), item("a2", "AHU-2", { bindings: { SAT: { entity_id: "sensor.u2_sat" } } }), item("old", "AHU-0", { archived: true })];
  assert.deepEqual(W.treeGroups(items, [T], "").map(g => [g.family, g.items.map(x => x.name)]), [["air_handling_unit", ["AHU-2", "AHU-10"]]]);
  assert.equal(W.treeGroups(items, [T], "u2 sat")[0].items.length, 1);
  assert.deepEqual(W.treeGroups(items, [T], "zzz"), []);
  const [hit] = W.findResults(items, [T], "ahu 2 supply");
  assert.deepEqual(hit.loc, { view: "editor", id: "a2", section: "points", point: "SAT" });
});

test("a free ID is proposed", () => {
  const slug = v => v.toLowerCase().replace(/[^a-z0-9]+/g, "_");
  assert.equal(W.freeId("HX 1", [], slug), "hx_1");
  assert.equal(W.freeId("HX 1", [{ id: "hx_1" }, { id: "hx_1_2" }], slug), "hx_1_3");
});
