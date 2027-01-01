import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { upsAction, upsDialog } from "../../custom_components/bms_equipment_builder/frontend/ups.js";

const root = new URL("../../custom_components/bms_equipment_builder/", import.meta.url);
const sola = JSON.parse(readFileSync(new URL("ups_page.json", root)));
const apc = JSON.parse(readFileSync(new URL("ups_apc_page.json", root)));
const raw = 'X<&>"\'';
const escaped = "X&lt;&amp;&gt;&quot;&#39;";
const map = {};
const states = {};
function put(domain, name, state, attributes = {}) {
  const id = domain + ".fixture_" + name;
  map[domain + "." + name] = id;
  states[id] = { state, attributes };
  return id;
}
function evaluate(template, entity = null, values = {}) {
  const js = template.trim().slice(3, -3)
    .replaceAll("@MAP@", JSON.stringify(map))
    .replaceAll("@FLAGS@", JSON.stringify(values.flags || []))
    .replaceAll("@TEMP_UNIT@", "°F")
    .replaceAll(/@[A-Z_]+@/g, "Fixture");
  return new Function("states", "entity", js)(states, entity);
}
function panels(cards) {
  return cards.flatMap(g => g.cards || []).flatMap(c => c.custom_fields?.p ? [c.custom_fields.p] : []);
}
function displays(tree) {
  const out = [];
  function walk(x) {
    if (!x || typeof x !== "object") return;
    if (typeof x.state_display === "string") out.push(x.state_display);
    Object.values(x).forEach(walk);
  }
  walk(tree);
  return out;
}
function literal(result) {
  assert.ok(result.includes(escaped), result);
  assert.ok(!result.includes(raw), result);
  assert.ok(!result.includes("&amp;lt;"), result);
}

test("SolaHD diagram, battery panel and measurement cards keep entity text inert", () => {
  put("binary_sensor", "usb_communication", "on");
  put("sensor", "last_valid_usb_data_age", "1");
  put("sensor", "temperature_provisional", "72.5", {unit_of_measurement: raw});
  put("sensor", "audible_alarm_setting", raw);
  const [diagram, , , battery] = panels(sola);
  literal(evaluate(diagram));
  literal(evaluate(battery));
  put("sensor", "audible_alarm_setting", "unknown");
  assert.match(evaluate(battery), /Audible alarm<\/span><b style="">—<\/b>/);
  put("sensor", "temperature_provisional", "72.5", {unit_of_measurement: "°F"});
  assert.match(evaluate(diagram), /72\.5 °F/);
  const temp = displays(sola).find(x => x.includes("unit_of_measurement"));
  literal(evaluate(temp, {state:"72.5",attributes:{unit_of_measurement:raw}}));
  assert.equal(evaluate(temp, {state:"72.5",attributes:{unit_of_measurement:"°F"}}), "72.5 °F");
});

test("APC diagram and panels escape BACnet text, raw states, and alarm friendly names", () => {
  put("sensor", "last_successful_poll", new Date().toISOString());
  put("binary_sensor", "lostupscomm", "off");
  put("sensor", "ups_state", "1", {bacnet_state_text:raw});
  put("sensor", "last_battery_transfer", "1", {bacnet_state_text:"No transfer"});
  put("sensor", "sensitivity", raw);
  put("sensor", "audible_alarm", "1", {bacnet_state_text:raw});
  put("binary_sensor", "alarm", "on", {friendly_name:"Fixture Alarm"});
  const alarm = put("binary_sensor", "upstempcritical", "on", {
    bacnet_object_type:"Binary Value",bacnet_instance:80,friendly_name:"Fixture "+raw
  });
  const [diagram, status, power, battery, alarms] = panels(apc.cards);
  for (const template of [diagram, status, power, battery, alarms]) {
    literal(evaluate(template, null, {flags:[alarm]}));
  }
  const text = apc.text_row.state_display;
  literal(evaluate(text, {state:"1",attributes:{bacnet_state_text:raw}}));
  literal(evaluate(text, {state:raw,attributes:{}}));
  assert.equal(evaluate(text,{state:"unknown",attributes:{}}),"Unavailable");
});

test("all measurement state_display templates refuse raw nonnumeric strings", () => {
  for (const template of [...displays(sola),...displays(apc)]) {
    const result = evaluate(template,{state:raw,attributes:{}});
    assert.ok(!result.includes(raw), template);
    if (!["Not ready","Not armed"].includes(result)) literal(result);
    assert.ok(!evaluate(template, {state:"unknown",attributes:{}}).includes(raw));
  }
});

test("setup panel keeps manual includes visible after preparing shared packages", async () => {
  const snippet = "packages:\n  bms_ups: !include bms_builder/solahd_sdu500.yaml\n";
  const preview = {snippet,token:"fixture",existing_packages:false,remove_sections:["wifi","captive_portal"],shared:[{file:"bms_builder/solahd_sdu500.yaml"}],others:[],changes:true};
  let device = {file:"node.yaml",label:"UPS",name:"node",state:"ready",network:"wifi",live:false};
  const calls = [];
  const el = {busy:false,ups:{devices:[device],file:device.file,network:"waveshare_eth",preview,added:null},render(){},
    async act(fn){await fn();},async call(kind,args){calls.push([kind,args]);return kind==="ups_devices"?{devices:[device]}:kind==="ups_code_preview"?preview:{backups:[]};}};
  const h = {esc:x=>String(x??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;"),button:(t,a)=>`<button data-action="${a}">${t}</button>`,field:(t,c)=>t+c,select:()=>"",tag:()=>""};
  let html = upsDialog(el,h);
  assert.match(html,/Prepare shared packages/);
  assert.match(html,/never edits your device YAML/);
  assert.match(html,/manually remove these Wi-Fi sections/);
  assert.match(html,/bms_ups: !include bms_builder\/solahd_sdu500.yaml/);
  assert.ok(!html.includes("Add code"));
  await upsAction(el,"ups-apply");
  assert.deepEqual(calls.map(c=>c[0]),["ups_code_apply","ups_devices"]);
  html = upsDialog(el,h);
  assert.match(html,/Edit and save your device YAML manually/);
  assert.match(html,/bms_ups: !include/);
  device = {...device,state:"installed"};
  await upsAction(el,"ups-refresh");
  assert.match(upsDialog(el,h),/Open ESPHome and press Install/);
});
