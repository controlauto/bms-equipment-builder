// Regression tests for the panel start-up (node --test tests/frontend).
// A minimal DOM stand-in: enough for the panel's constructor, render() and custom element
// upgrade. Home Assistant can create the panel element and assign `hass` before this module
// has called customElements.define(); the upgrade is reproduced the way browsers do it: the
// existing element gets the class prototype and the constructor runs on it.

import test from "node:test";
import assert from "node:assert/strict";

class FakeRoot {
  constructor() { this.innerHTML = ""; }
  addEventListener() {}
  querySelector() { return null; }
  querySelectorAll() { return []; }
}
let upgrading = null;
globalThis.HTMLElement = class {
  constructor() {
    if (upgrading) { const el = upgrading; upgrading = null; return el; }
  }
  attachShadow() { this.shadowRoot = new FakeRoot(); return this.shadowRoot; }
};
const registry = new Map();
globalThis.customElements = {
  get: (name) => registry.get(name),
  define: (name, cls) => registry.set(name, cls),
};
globalThis.window = globalThis;

const TAG = "bms-equipment-builder-panel";
const CATALOG = { templates: [], protocols: {}, blocks: {} };

function upgrade(el) {
  const Panel = customElements.get(TAG);
  Object.setPrototypeOf(el, Panel.prototype);
  upgrading = el;
  new Panel();
  return el;
}

// A fake Home Assistant connection. Each request waits for the test to answer it, unless an
// automatic answer is configured for its type.
function fakeHass(auto = {}) {
  const sent = [];
  const hass = {
    sent,
    callWS(msg) {
      const type = msg.type.split("/").pop();
      return new Promise((resolve, reject) => {
        const req = { type, msg, resolve, reject };
        sent.push(req);
        if (auto[type] !== undefined) {
          const answer = auto[type];
          queueMicrotask(() => (answer instanceof Error ? reject(answer) : resolve(answer)));
        }
      });
    },
  };
  return hass;
}
const ANSWERS = {
  catalog: CATALOG,
  list: {
    items: [
      {
        id: "unit_1",
        name: "UNIT-1",
        location: "",
        template_name: "Template",
        protocol: "unassigned",
        readiness: { mapped: 0, total: 1, status: "Draft" },
      },
    ],
    quarantined: [],
  },
  activity: { events: [] },
  systems: { systems: [] },
};
const count = (hass, type) => hass.sent.filter((r) => r.type === type).length;
const settle = () => new Promise((r) => setTimeout(r, 0));

// The module defines the element at the end, after awaiting its imports.
const preDefine = new HTMLElement();
const earlyHass = fakeHass(ANSWERS);
preDefine.hass = earlyHass; // assigned before customElements.define(): an own property
await import("../../custom_components/bms_equipment_builder/frontend/builder.js");
const Panel = customElements.get(TAG);

test("hass assigned before the element is defined still starts the load", async () => {
  assert.ok(Object.prototype.hasOwnProperty.call(preDefine, "hass"));
  const el = upgrade(preDefine);
  await el.loadPromise;
  await settle();
  assert.equal(Object.prototype.hasOwnProperty.call(el, "hass"), false);
  assert.equal(el.hass, earlyHass);
  assert.equal(el.loadState, "ready");
  assert.equal(count(earlyHass, "catalog"), 1);
  assert.equal(el.items.length, 1);
  assert.match(el.shadowRoot.innerHTML, /Equipment Manager/);
});

test("hass assigned after connection starts exactly one load", async () => {
  const el = new Panel();
  el.connectedCallback();
  assert.match(el.shadowRoot.innerHTML, /Waiting for the Home Assistant connection\./);
  const hass = fakeHass(ANSWERS);
  el.hass = hass;
  assert.match(el.shadowRoot.innerHTML, /Loading the template catalog/);
  await el.loadPromise;
  assert.equal(el.loadState, "ready");
  assert.equal(count(hass, "catalog"), 1);
  assert.equal(count(hass, "list"), 1);
});

test("frequent hass updates neither repeat nor restart the load", async () => {
  const el = new Panel();
  el.connectedCallback();
  const hass = fakeHass();
  for (let i = 0; i < 25; i++) el.hass = { ...hass, callWS: hass.callWS };
  assert.equal(hass.sent.length, 1);
  assert.equal(hass.sent[0].type, "catalog");
  hass.sent[0].resolve(CATALOG);
  await settle();
  for (let i = 0; i < 25; i++) el.hass = { ...hass, callWS: hass.callWS };
  assert.equal(count(hass, "list"), 1);
  hass.sent.find((r) => r.type === "list").resolve(ANSWERS.list);
  await settle();
  for (let i = 0; i < 25; i++) el.hass = { ...hass, callWS: hass.callWS };
  await settle();
  assert.equal(el.loadState, "ready");
  assert.equal(count(hass, "catalog"), 1);
  assert.equal(count(hass, "list"), 1);
});

test("a catalog error names the step and Retry recovers without reloading", async () => {
  const el = new Panel();
  el.connectedCallback();
  const hass = fakeHass({ ...ANSWERS, catalog: new Error("Unknown command.") });
  el.hass = hass;
  await el.loadPromise;
  assert.equal(el.loadState, "error");
  assert.match(el.shadowRoot.innerHTML, /Failed step: template catalog\. Unknown command\./);
  assert.match(el.shadowRoot.innerHTML, /data-action="retry-load"/);
  el.hass = hass; // updates while in error do not retry on their own
  assert.equal(count(hass, "catalog"), 1);
  const ok = fakeHass(ANSWERS);
  el.hass = ok;
  await el.retryLoad();
  assert.equal(el.loadState, "ready");
  assert.equal(count(ok, "catalog"), 1);
});

test("a timeout is reported, and a late answer of that attempt cannot overwrite the retry", async () => {
  const el = new Panel();
  el.loadTimeout = 30;
  el.connectedCallback();
  const hass = fakeHass(); // never answers on its own
  el.hass = hass;
  await el.loadPromise;
  assert.equal(el.loadState, "error");
  assert.match(el.shadowRoot.innerHTML, /Failed step: template catalog\. No answer from Home Assistant after 0 s/);
  const stale = hass.sent[0];

  const retry = el.retryLoad();
  const second = hass.sent.filter((r) => r.type === "catalog")[1];
  const retried = { templates: [{ id: "fresh" }], protocols: {}, blocks: {} };
  second.resolve(retried);
  await settle();
  hass.sent.find((r) => r.type === "list").resolve(ANSWERS.list);
  await retry;
  assert.equal(el.loadState, "ready");

  stale.resolve({ templates: [{ id: "stale" }], protocols: {}, blocks: {} }); // late answer
  await settle();
  assert.equal(el.catalog.templates[0].id, "fresh");
  assert.equal(el.loadState, "ready");
});

test("an inventory failure names its step", async () => {
  const el = new Panel();
  el.connectedCallback();
  el.hass = fakeHass({ ...ANSWERS, list: new Error("Store unavailable") });
  await el.loadPromise;
  assert.equal(el.loadState, "error");
  assert.match(el.shadowRoot.innerHTML, /Failed step: equipment inventory\. Store unavailable/);
});

test("optional activity and systems never hide the inventory", async () => {
  const el = new Panel();
  el.loadTimeout = 30;
  el.connectedCallback();
  const { activity, systems, ...required } = ANSWERS;
  const hass = fakeHass({ ...required, activity: new Error("activity failed") }); // systems hangs
  el.hass = hass;
  const loading = el.loadPromise;
  await settle();
  await settle();
  assert.equal(el.loadState, "ready"); // inventory shown while systems is still pending
  assert.match(el.shadowRoot.innerHTML, /Equipment Manager/);
  await loading; // extras finish (systems times out)
  assert.deepEqual(el.activity, []);
  assert.deepEqual(el.systems, []);
  assert.match(el.shadowRoot.innerHTML, /Equipment Manager/);
});

test("load states and failures are translated to Spanish", async () => {
  const { translate } = await import(
    "../../custom_components/bms_equipment_builder/frontend/i18n.js"
  );
  assert.equal(translate("Loading the template catalog…", "es"), "Cargando el catálogo de plantillas…");
  assert.equal(
    translate("Failed step: template catalog. No answer from Home Assistant after 20 s", "es"),
    "Paso fallido: catálogo de plantillas. Sin respuesta de Home Assistant tras 20 s",
  );
  assert.equal(
    translate("Failed step: equipment inventory. Store unavailable", "es"),
    "Paso fallido: inventario de equipos. Store unavailable",
  );
});


test("equipment creation dialog discloses operable controls only when enabled", () => {
  const el = new Panel();
  const preview = { title: "HX-1", url_path: "bms-eq-hx-1" };
  el.dashboardPreview = { ...preview, overrides: { enabled: false } };
  assert.match(el.dialog(), /Monitoring only. No operable controls/);
  assert.doesNotMatch(el.dialog(), /Operable controls are enabled/);
  el.dashboardPreview = { ...preview, overrides: { enabled: true } };
  assert.match(el.dialog(), /Operable controls are enabled/);
  assert.match(el.dialog(), /setpoints and alarm reset actions/);
  assert.doesNotMatch(el.dialog(), /No operable controls/);
});

test("system creation dialog discloses operable controls only when enabled", async () => {
  const { newSystem } = await import("../../custom_components/bms_equipment_builder/frontend/systems.js");
  const el = new Panel();
  el.items = [{ id: "hx_1", name: "HX-1" }, { id: "hx_2", name: "HX-2" }];
  el.sys = { ...newSystem(["hx_1", "hx_2"]), creating: true };
  const preview = { url_path: "bms-sys-plant", composition: [], overview: "", pid: {} };
  el.sys.preview = { ...preview, operable: false };
  assert.match(el.dialog(), /Monitoring only. No operable controls/);
  el.sys.preview = { ...preview, operable: true };
  assert.match(el.dialog(), /Operable controls are enabled/);
  assert.doesNotMatch(el.dialog(), /No operable controls/);
});


test("system dashboard requires confirmation again if permissions change", async () => {
  const { newSystem, systemAction } = await import("../../custom_components/bms_equipment_builder/frontend/systems.js");
  const calls = [];
  const el = {
    sys: { ...newSystem(["hx_1", "hx_2"]), creating: true, preview: { operable: false } },
    call: async kind => { calls.push(kind); return { operable: true }; },
    act: async fn => { await fn(); },
    message: msg => calls.push(msg),
    _hass: { callWS: async () => { throw new Error("Dashboard creation must not start"); } }
  };
  await systemAction(el, "sys-create-confirm");
  assert.equal(el.sys.creating, true);
  assert.equal(el.sys.preview.operable, true);
  assert.deepEqual(calls, ["system_preview", "Control permissions changed. Review the refreshed preview before confirming."]);
});
