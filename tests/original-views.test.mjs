import assert from "node:assert/strict";
import {test} from "node:test";
import {attachOriginalDrawings,originalDrawings} from "../custom_components/bms_equipment_builder/frontend/original-views.js";

const floorplan = image => ({type:"custom:floorplan-card",config:{image, functions:"private logic"}});
const view = {path:"water",cards:[{type:"conditional",card:{type:"vertical-stack",cards:[
  floorplan("/local/test/water.svg?v=1"),floorplan("/local/test/water.svg?v=1"),
  floorplan("https://example.invalid/external.svg"),floorplan("/local/../outside.svg"),
]}}]};
test("extracts only a local drawing once, strips controls and site logic",()=>{
  const images=originalDrawings(view);
  assert.equal(images.length,1);
  assert.equal(images[0].image,"/local/test/water.svg?v=1");
  assert.equal(images[0].tap_action.action,"none");
  assert.ok(!JSON.stringify(images).includes("private logic"));
});
test("reuses source configuration for a combined dashboard and tolerates missing views",async()=>{
  const records=["water","other"].map(path=>({dashboard_url:"/process/"+path}));
  const links=records.map(r=>({type:"markdown",content:"[Open original equipment view]("+r.dashboard_url+")"}));
  const preview={config:{views:[{cards:[{type:"vertical-stack",cards:links}]}]}};
  let reads=0;
  await attachOriginalDrawings(preview,records,async path=>{
    assert.equal(path,"process");reads++;return {views:[view]};
  });
  assert.equal(reads,1);
  const cards=preview.config.views[0].cards[0].cards;
  assert.deepEqual(cards.map(c=>c.type),["markdown","picture","markdown"]);
  assert.equal(cards.at(-1),links[1]);
});
