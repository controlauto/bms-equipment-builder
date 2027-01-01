// Engineering workbench of the BMS Equipment Builder panel: the equipment tree, the sections of
// one equipment, guided next steps, point picker, quick find, undo and safe navigation.
// The first half is plain logic without a page (tested with node); the second half draws it.
// Nothing here commands equipment: it edits the engineering record and reads live states.

export const FAMILY_NAME = {
  air_handling_unit: "Air handlers",
  heat_exchanger: "Heat exchangers",
  hydronic_pump_group: "Pumps",
  chilled_water_plant: "Chiller plants",
  cooling_tower: "Cooling towers",
  steam_deaerator: "Steam plant",
  perimeter_heat: "Heating zones",
  vfd: "Drives (VFD)",
  ups: "UPS",
  alarm_fdd: "Fault detection",
};
export const SECTIONS = [
  ["overview", "Overview"],
  ["points", "Points"],
  ["drawing", "Drawing"],
  ["live", "Live values"],
  ["checks", "Checks"],
  ["deliver", "Dashboard & files"],
  ["details", "Details"],
];
const TOOLS = [
  ["manager", "Equipment Manager"],
  ["library", "Template Library"],
  ["logic", "Logic Lab"],
];
export const POINT_FILTERS = [
  ["all", "All"],
  ["missing", "Missing"],
  ["review", "Check units"],
  ["offline", "No data"],
  ["safety", "Safeties"],
  ["na", "Not in this equipment"],
];
const STATE_TEXT = {
  ok: ["Ready", "ok"],
  review: ["Check units", "amber"],
  offline: ["No data", "danger"],
  missing: ["Missing", "gray"],
  na: ["Not in this equipment", "gray"],
};
const NO_DATA = ["unavailable", "unknown"];
const PICKABLE = {
  binary: /^(binary_sensor|switch|input_boolean)\./,
  analog: /^(sensor|number|input_number|climate)\./,
  other: /^(sensor|binary_sensor|number|switch|input_number|input_boolean|climate|select|input_select)\./,
};

/* ---------------------------------------------------------------- logic */

export const bound = b => !!(b && (b.entity_id || Object.values(b.settings || {}).some(Boolean)));

/** Text that changes only when the engineer changed something: looking at a point creates an
 *  empty binding, which is not a change. */
export function signature(draft) {
  if (!draft) return "";
  const keep = Object.entries(draft.bindings || {}).filter(
    ([, b]) => bound(b) || b.notes || b.unit_verified,
  );
  const sorted = v =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(Object.keys(v).sort().map(k => [k, sorted(v[k])]))
      : v;
  return JSON.stringify(sorted({ ...draft, bindings: Object.fromEntries(keep) }));
}

export function liveText(states, id) {
  const s = id && states?.[id];
  if (!s) return "Unavailable";
  if (NO_DATA.includes(s.state)) return s.state === "unknown" ? "Unknown" : "Unavailable";
  const unit = s.attributes?.unit_of_measurement;
  const n = s.state !== "" && Number(s.state);
  const text = Number.isFinite(n) && s.state !== "" ? String(Math.round(n * 100) / 100) : String(s.state);
  return text + (unit ? " " + unit : "");
}

export function pointState(point, draft, states) {
  if (draft.not_applicable?.[point.tag]) return "na";
  const b = draft.bindings?.[point.tag];
  if (!bound(b)) return "missing";
  if (b.entity_id && states) {
    const s = states[b.entity_id];
    if (!s || NO_DATA.includes(s.state)) return "offline";
  }
  return point.engineering_unit && !b.unit_verified ? "review" : "ok";
}

export function pointCounts(template, draft, states) {
  const out = { all: template.points.length, missing: 0, review: 0, offline: 0, safety: 0, na: 0, ok: 0 };
  for (const p of template.points) {
    out[pointState(p, draft, states)]++;
    if (p.role === "safety_feedback") out.safety++;
  }
  return out;
}

export function filterPoints(template, draft, states, filter, query) {
  const words = plain(query).split(" ").filter(Boolean);
  return template.points.filter(p => {
    const st = pointState(p, draft, states);
    if (filter === "safety" ? p.role !== "safety_feedback" : filter && filter !== "all" && st !== filter) return false;
    const text = plain([p.tag, p.label, draft.bindings?.[p.tag]?.entity_id].join(" "));
    return words.every(w => text.includes(w));
  });
}

/** Lower case, without accents or separators, so "sat 1" finds "SAT_1". */
export function plain(v) {
  return String(v ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9°%]+/g, " ")
    .trim();
}
const sameUnit = v => String(v || "").replace(/₂/g, "2").replace(/[\s°]/g, "").toLowerCase();

/** Entities that fit a point, best first: right kind only, then the right unit, then the name. */
export function searchEntities(states, point, query, { used = [], near = "", limit = 25 } = {}) {
  const kind = PICKABLE[point.data_type] || PICKABLE.other;
  const words = plain(query).split(" ").filter(Boolean);
  const nearWords = [...new Set(plain(near).split(" "))].filter(w => w.length > 1 || /\d/.test(w));
  const taken = new Set(used);
  const found = [];
  for (const [id, s] of Object.entries(states || {})) {
    if (!kind.test(id) || taken.has(id)) continue;
    const name = s.attributes?.friendly_name || id;
    const text = plain(name + " " + id);
    if (!words.every(w => text.includes(w))) continue;
    const unit = s.attributes?.unit_of_measurement || "";
    const unitOk = !point.engineering_unit || sameUnit(unit) === sameUnit(point.engineering_unit);
    const closeness = nearWords.filter(w => ` ${text} `.includes(` ${w} `)).length;
    if (!words.length && !closeness) continue; // no search yet: only this equipment's entities
    const label = plain(point.label).split(" ").filter(w => w.length > 2 && text.includes(w)).length;
    found.push({
      entity_id: id, name, unit, unitOk,
      score: (unitOk ? 100 : 0) + closeness * 10 + label * 5 - (NO_DATA.includes(s.state) ? 20 : 0),
    });
  }
  found.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  return found.slice(0, limit);
}

/** Worst thing first: one level and one short text per equipment. */
export function equipmentStatus(item) {
  const r = item.readiness || {}, c = item.insights?.counts || {};
  const n = (count, one, many) => count + " " + (count === 1 ? one : many);
  if (item.archived) return { level: "gray", text: "Archived" };
  if (c.critical) return { level: "danger", text: n(c.critical, "problem", "problems") };
  if (r.health?.offline) return { level: "danger", text: n(r.health.offline, "point without data", "points without data") };
  if ((r.mapped || 0) < (r.total || 0)) return { level: "gray", text: n(r.total - r.mapped, "point missing", "points missing") };
  if (c.warning) return { level: "amber", text: n(c.warning, "warning", "warnings") };
  if (r.health?.stale) return { level: "amber", text: n(r.health.stale, "old value", "old values") };
  return { level: "ok", text: "Ready" };
}

export const ITEM_FILTERS = [
  ["all", "All"],
  ["attention", "Need attention"],
  ["incomplete", "Points missing"],
  ["archived", "Archived"],
];
export function filterItems(items, filter) {
  return items.filter(x => {
    if (filter === "archived") return x.archived;
    if (x.archived) return false;
    if (filter === "attention") return ["danger", "amber"].includes(equipmentStatus(x).level);
    if (filter === "incomplete") return (x.readiness?.mapped || 0) < (x.readiness?.total || 0);
    return true;
  });
}

const itemText = x =>
  plain([x.name, x.id, x.location, x.template_name, ...Object.values(x.bindings || {}).map(b => b.entity_id)].join(" "));

/** Tree of equipment by family: [{family, items}], only families that have something to show. */
export function treeGroups(items, templates, query) {
  const family = new Map(templates.map(t => [t.id, t.family]));
  const words = plain(query).split(" ").filter(Boolean);
  const groups = new Map(Object.keys(FAMILY_NAME).map(k => [k, []]));
  for (const x of items) {
    if (x.archived) continue;
    const text = itemText(x);
    if (!words.every(w => text.includes(w))) continue;
    const f = family.get(x.template_id) || "alarm_fdd";
    if (!groups.has(f)) groups.set(f, []);
    groups.get(f).push(x);
  }
  const byName = (a, b) => String(a.name).localeCompare(String(b.name), undefined, { numeric: true });
  return [...groups].filter(([, l]) => l.length).map(([key, l]) => ({ family: key, items: l.sort(byName) }));
}

/** What is left to do, in working order. Each step says where it is done. */
export function nextSteps(draft, template, { dirty = false, states = null, dashboard = false } = {}) {
  const c = pointCounts(template, draft, states);
  const safeties = template.points.filter(p => p.role === "safety_feedback" && pointState(p, draft, states) === "missing");
  const passed = template.tests.filter(t => draft.checks?.[t.id]?.result === "pass").length;
  const n = (count, one, many) => count + " " + (count === 1 ? one : many);
  return [
    { id: "name", label: "Name the equipment", section: "details", done: !!(draft.name && draft.id), detail: "" },
    { id: "points", label: "Connect the points", section: "points", filter: "missing", done: c.missing === 0,
      detail: c.missing ? n(c.missing, "point missing", "points missing") : "" },
    { id: "units", label: "Confirm the units", section: "points", filter: "review", done: c.review === 0 && c.missing < c.all,
      detail: c.review ? n(c.review, "point to confirm", "points to confirm") : "" },
    { id: "safety", label: "Connect the safeties", section: "points", filter: "safety", done: !safeties.length,
      detail: safeties.length ? safeties.map(p => p.tag).join(", ") : "" },
    { id: "save", label: "Save the equipment", section: "overview", action: "save", done: !!draft.revision && !dirty,
      detail: draft.revision ? "" : "It is not in Home Assistant yet" },
    { id: "checks", label: "Record the field checks", section: "checks", done: passed === template.tests.length,
      detail: passed + " / " + template.tests.length },
    { id: "dashboard", label: "Create the dashboard", section: "deliver", done: !!dashboard, detail: "" },
  ];
}

/** Quick find: equipment, its points, and the pages of the panel. */
export function findResults(items, templates, query, limit = 12) {
  const words = plain(query).split(" ").filter(Boolean);
  const hit = text => words.every(w => plain(text).includes(w));
  const out = [];
  for (const x of items) {
    if (!x.archived && hit(x.name + " " + x.id + " " + (x.location || "")))
      out.push({ kind: "Equipment", label: x.name, note: x.location || x.template_name || "", loc: { view: "editor", id: x.id, section: "overview" } });
  }
  for (const [view, label] of TOOLS) if (words.length && hit(label)) out.push({ kind: "Page", label, note: "", loc: { view } });
  if (words.length) {
    const byId = new Map(templates.map(t => [t.id, t]));
    for (const x of items) {
      if (x.archived || out.length > 60) continue;
      for (const p of byId.get(x.template_id)?.points || []) {
        const eid = x.bindings?.[p.tag]?.entity_id || "";
        if (hit([x.name, p.tag, p.label, eid].join(" ")))
          out.push({ kind: "Point", label: x.name + " › " + p.tag, note: eid, loc: { view: "editor", id: x.id, section: "points", point: p.tag } });
      }
    }
  }
  return out.slice(0, limit);
}

export function freeId(name, items, slug) {
  const base = slug(name);
  const used = new Set(items.map(x => x.id));
  if (!base || !used.has(base)) return base;
  for (let i = 2; ; i++) if (!used.has(base.slice(0, 44) + "_" + i)) return base.slice(0, 44) + "_" + i;
}

/** Undo and redo of the record being edited. */
export class History {
  constructor() { this.reset(null); }
  reset(draft) { this.past = []; this.future = []; this.key = null; this.now = draft ? JSON.stringify(draft) : null; this.sig = signature(draft); }
  /** Call after anything that may have changed the draft; keeps one step per real change.
   *  Typing in one field (`key`) is a single step. */
  track(draft, key = null) {
    const sig = signature(draft);
    if (sig === this.sig) return false;
    const typing = key && key === this.key && this.past.length;
    this.key = key;
    if (this.now && !typing) this.past.push(this.now);
    if (this.past.length > 100) this.past.shift();
    this.future = []; this.now = JSON.stringify(draft); this.sig = sig;
    return true;
  }
  move(from, to) {
    if (!from.length) return null;
    this.key = null;
    to.push(this.now); this.now = from.pop();
    const draft = JSON.parse(this.now);
    this.sig = signature(draft);
    return draft;
  }
  undo() { return this.move(this.past, this.future); }
  redo() { return this.move(this.future, this.past); }
}

/* ---------------------------------------------------------- navigation */

const UI_KEY = "bms-builder:ui";
const DRAFT_KEY = "bms-builder:draft";
const store = kind => { try { return globalThis[kind] || null; } catch { return null; } };
export function loadUi() {
  const ui = { tree: 270, collapsed: false, groups: {} };
  try { return { ...ui, ...JSON.parse(store("localStorage")?.getItem(UI_KEY) || "{}") }; } catch { return ui; }
}
function saveUi(el) { try { store("localStorage")?.setItem(UI_KEY, JSON.stringify(el.ui)); } catch { /* private window */ } }

/** An unsaved draft survives a visit to another Home Assistant page in the same browser tab. */
export function stashDraft(el) {
  try {
    const s = store("sessionStorage");
    if (el.draft && el.dirty()) s?.setItem(DRAFT_KEY, JSON.stringify({ draft: el.draft, saved: el.savedJson, section: el.section }));
    else if (el.loadState === "ready") s?.removeItem(DRAFT_KEY);
  } catch { /* private window */ }
}
export function unstashDraft(el) {
  try {
    const s = store("sessionStorage"), raw = s?.getItem(DRAFT_KEY);
    if (!raw || el.draft) return false;
    s.removeItem(DRAFT_KEY);
    const kept = JSON.parse(raw);
    if (!el.catalog.templates.some(t => t.id === kept.draft?.template_id)) return false;
    el.editRecord(kept.draft);
    el.savedJson = kept.saved;
    el.section = kept.section || "overview";
    el.message("Your unsaved changes are still here. Save or discard them.");
    return true;
  } catch { return false; }
}

const here = el => ({ view: el.view, id: el.draft ? el.draft.id : "", section: el.section, point: el.point });
const sameLoc = (a, b) => a.view === b.view && (a.view !== "editor" || (a.id === b.id && a.section === b.section));

/** Go somewhere. The way back is always kept, and unsaved changes are never dropped silently. */
export function go(el, loc, { back = false } = {}) {
  const from = here(el);
  const move = () => {
    if (loc.view === "editor") {
      if (!el.draft || el.draft.id !== loc.id) {
        const item = el.items.find(x => x.id === loc.id);
        if (!item) { el.view = "manager"; el.message("That equipment is no longer in the inventory.", true); el.render(); return; }
        el.editRecord(item);
      }
      el.section = loc.section || "overview";
      if (loc.point) { el.point = loc.point; el.pick = null; }
      if (loc.filter !== undefined) { el.pointFilter = loc.filter; el.mappedSearch = ""; }
    }
    el.view = loc.view;
    el.drawer = false; el.find = null; el.pointOpen = !!loc.point;
    if (!back && !sameLoc(from, here(el))) { el.trail.push(from); if (el.trail.length > 50) el.trail.shift(); }
    el.message("");
    el.ui.last = loc.view === "editor" ? { id: el.draft.id, section: el.section } : null;
    saveUi(el);
    el.scrollTop = !sameLoc(from, here(el));
    el.render();
    entered(el);
  };
  if (loc.view === "editor" && el.draft && el.draft.id !== loc.id) leave(el, move);
  else move();
}

/** Run `then` once the unsaved changes are saved or discarded by the user. */
export function leave(el, then) {
  if (!el.draft || !el.dirty()) { then(); return; }
  el.leaving = then;
  el.render();
}

/** Work a section needs when it opens; read-only requests to Home Assistant. */
export function entered(el) {
  if (el.view !== "editor" || !el.draft) return;
  if (el.section === "points" && el.draft.id && el.draft.name && el.suggestedFor !== el.draft.id) findPoints(el, true);
  if (el.section === "drawing" && el.draft.revision) loadDrawing(el);
}

async function findPoints(el, quiet) {
  const id = el.draft.id;
  el.suggestedFor = id;
  try {
    const r = await el.call("suggest", { equipment: el.draft });
    if (el.draft?.id !== id) return;
    el.suggestions = r.suggestions;
    if (!quiet) el.message(r.suggestions.length + " point suggestions. Review before applying.");
  } catch (e) {
    if (!quiet) el.message(e?.message || String(e), true);
  }
  el.render();
}

async function loadDrawing(el) {
  const key = el.draft.id + "@" + el.draft.revision;
  if (el.drawing?.key === key && !el.drawing.error) return;
  const mine = (el.drawing = { key });
  el.render();
  try { mine.data = await el.timed(el.call("dashboard_preview", { equipment_id: el.draft.id })); }
  catch (e) { mine.error = e?.message || String(e); }
  if (el.drawing === mine) el.render();
}

/* -------------------------------------------------------------- actions */

/** Returns true when the action belongs to the workbench. */
export async function wbAction(el, a, id) {
  const d = el.draft;
  if (a === "nav") { go(el, { view: id }); return true; }
  if (a === "open") { go(el, { view: "editor", id, section: "overview" }); return true; }
  if (a === "monitor") { go(el, { view: "editor", id, section: "live" }); return true; }
  if (a === "resume") { go(el, { view: "editor", id: d?.id, section: el.section }); return true; }
  if (a === "section") { go(el, { view: "editor", id: d.id, section: id }); return true; }
  if (a === "step-go") {
    const s = el.steps().find(x => x.id === id);
    if (s) go(el, { view: "editor", id: d.id, section: s.section, filter: s.filter });
    return true;
  }
  if (a === "go-back") {
    const to = el.trail.pop();
    if (to) {
      const known = to.view !== "editor" || (d && d.id === to.id) || el.items.some(x => x.id === to.id);
      go(el, known ? to : { view: "manager" }, { back: true });
    }
    return true;
  }
  if (a === "point") { el.point = id; el.pick = null; el.pointOpen = true; el.render(); return true; }
  if (a === "point-close") { el.pointOpen = false; el.render(); return true; }
  if (a === "point-filter") { el.pointFilter = id; el.render(); return true; }
  if (a === "point-next") {
    const list = filterPoints(el.template(), d, el._hass?.states, "missing", "");
    if (list.length) { el.point = list[0].tag; el.pick = null; el.pointOpen = true; el.pointFilter = "all"; el.mappedSearch = ""; }
    el.render(); return true;
  }
  if (a === "item-filter") { el.itemFilter = id; el.render(); return true; }
  if (a === "pick-open") { el.pick = ""; el.render(); return true; }
  if (a === "pick-close") { el.pick = null; el.render(); return true; }
  if (a === "pick-use") {
    const b = el.binding(el.point);
    if (b.entity_id !== id) { b.unit_verified = false; delete (d.alarm_reviews || {})[el.point]; }
    b.entity_id = id;
    if (!b.protocol || b.protocol === "unassigned") b.protocol = "ha_entity";
    delete (d.not_applicable || {})[el.point];
    el.suggestions = (el.suggestions || []).filter(r => r.tag !== el.point);
    el.validation = null; el.pick = null; el.render(); return true;
  }
  if (a === "pick-clear") {
    delete d.bindings[el.point]; delete (d.alarm_reviews || {})[el.point];
    d.trend_points = (d.trend_points || []).filter(t => t !== el.point);
    el.validation = null; el.pick = null; el.suggestedFor = null; el.render(); return true;
  }
  if (a === "na-on") {
    delete d.bindings[el.point]; delete (d.alarm_reviews || {})[el.point];
    d.trend_points = (d.trend_points || []).filter(t => t !== el.point);
    (d.not_applicable ||= {})[el.point] = "Not installed on this equipment";
    el.validation = null; el.render(); return true;
  }
  if (a === "na-off") { delete d.not_applicable[el.point]; el.validation = null; el.render(); return true; }
  if (a === "find-points") { await findPoints(el, false); return true; }
  if (a === "adv") { (el.adv ||= {})[id] = !el.adv[id]; el.render(); return true; }
  if (a === "check-set") {
    const [test, result] = id.split("|");
    d.checks[test] = { ...(d.checks[test] || { evidence: "" }), result }; el.render(); return true;
  }
  if (a === "undo" || a === "redo") {
    const draft = el.history[a]();
    if (draft) { el.draft = draft; el.validation = null; el.pick = null; el.message(a === "undo" ? "Change undone." : "Change repeated."); }
    el.render(); return true;
  }
  if (a === "discard") {
    if (el.savedJson) { el.draft = JSON.parse(el.savedJson); el.validation = null; el.message("Changes discarded. Undo brings them back."); el.render(); }
    else if (window.confirm("Discard this new equipment? It was never saved.")) { el.draft = null; el.trail = []; go(el, { view: "manager" }, { back: true }); }
    return true;
  }
  if (a === "leave-stay") { el.leaving = null; el.render(); return true; }
  if (a === "leave-discard") { const then = el.leaving; el.leaving = null; el.draft = null; then?.(); return true; }
  if (a === "leave-save") {
    const then = el.leaving; el.leaving = null;
    await el.act(() => el.saveDraft());
    if (!el.error) then?.();
    return true;
  }
  if (a === "find-open") { el.find = { q: "", i: 0 }; el.render(); return true; }
  if (a === "find-close") { el.find = null; el.render(); return true; }
  if (a === "find-go") { const r = findResults(el.items, el.catalog.templates, el.find.q)[Number(id)]; if (r) go(el, r.loc); return true; }
  if (a === "help") { el.help = !el.help; el.render(); return true; }
  if (a === "tree-toggle") {
    if (window.matchMedia?.("(max-width:800px)").matches) el.drawer = !el.drawer;
    else { el.ui.collapsed = !el.ui.collapsed; saveUi(el); }
    el.render(); return true;
  }
  if (a === "tree-group") { el.ui.groups[id] = !el.ui.groups[id]; saveUi(el); el.render(); return true; }
  if (a === "ha-menu") { el.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true })); return true; }
  if (a === "notice-close") { el.message(""); el.render(); return true; }
  if (a === "draw-show") { el.drawShow = id; el.render(); return true; }
  if (a === "draw-retry") { el.drawing = null; loadDrawing(el); return true; }
  if (a === "new") { leave(el, () => { el.drawer = false; el.wizard = { template: id || "", q: "", name: "", id: "", location: "" }; el.render(); }); return true; }
  if (a === "wiz-type" && id === "ups_sdu500") { await el.doAction("ups-open"); return true; }
  if (a === "wiz-type") { el.wizard.template = id; el.render(); return true; }
  if (a === "wiz-back") { el.wizard.template = ""; el.render(); return true; }
  if (a === "wiz-close") { el.wizard = null; el.render(); return true; }
  if (a === "wiz-create") {
    const w = el.wizard, rid = w.id || freeId(w.name, el.items, el.slug);
    if (!w.name.trim() || !rid) throw new Error("Write a name for the equipment");
    if (el.items.some(x => x.id === rid)) throw new Error("That equipment ID is already used");
    const from = here(el);
    el.newRecord(w.template);
    Object.assign(el.draft, { name: w.name.trim(), id: rid, location: w.location.trim(), protocol: "ha_entity" });
    el.history.reset(el.draft);
    el.wizard = null; el.view = "editor"; el.section = "points"; el.pointFilter = "all"; el.trail.push(from);
    el.message("Now connect its points. Nothing is saved until you press Save.");
    el.render(); entered(el); return true;
  }
  return false;
}

/** Returns true when the field belongs to the workbench. */
export function wbChange(el, e) {
  const key = e.target.dataset?.field, val = e.target.value;
  if (!key?.startsWith("wb:")) return false;
  if (e.type !== "input") return true; // drawn while typing; the later "change" has nothing new
  const f = key.slice(3);
  if (f === "tree") el.treeQuery = val;
  else if (f === "find") el.find = { q: val, i: 0 };
  else if (f === "pick") el.pick = val;
  else if (f === "na") { if (el.draft.not_applicable) el.draft.not_applicable[el.point] = val; return true; }
  else if (f.startsWith("wiz-") && el.wizard) {
    const k = f.slice(4);
    el.wizard[k] = k === "id" ? el.slug(val) : val;
    if (k === "location" || k === "id") return true;
  }
  if (!e.isComposing) el.render();
  return true;
}

export function wbKey(el, e) {
  const t = e.composedPath?.()[0] || e.target;
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName || "") && t.type !== "checkbox";
  const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  const run = (a, id) => { e.preventDefault(); e.stopPropagation(); el.doAction(a, id); };
  if (el.loadState !== "ready") return;
  if (e.key === "Escape") {
    const close = [["leaving", "leave-stay"], ["find", "find-close"], ["wizard", "wiz-close"], ["ups", "ups-close"], ["help", "help"], ["insightsView", "insights-close"], ["suggestAllView", "suggest-all-close"], ["historyView", "history-close"], ["modal", "modal-close"], ["dashboardPreview", "dashboard-cancel"]].find(([f]) => el[f]);
    if (close) run(close[1]);
    else if (el.pick !== null) run("pick-close");
    else if (el.pointOpen) run("point-close");
    return;
  }
  if (el.find && ["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) {
    const n = findResults(el.items, el.catalog.templates, el.find.q).length;
    if (e.key === "Enter") { if (n) run("find-go", String(el.find.i)); return; }
    e.preventDefault(); if (n) el.find.i = (el.find.i + (e.key === "ArrowDown" ? 1 : n - 1)) % n; el.render(); return;
  }
  if (el.modalOpen()) return;
  if (mod && k === "s" && el.view === "editor") { e.preventDefault(); if (el.dirty()) run("save"); return; }
  if (typing) return;
  if (mod && k === "z" && el.view === "editor") { run(e.shiftKey ? "redo" : "undo"); return; }
  if (mod && k === "y" && el.view === "editor") { run("redo"); return; }
  if (!mod && !e.altKey && e.key === "/") { run("find-open"); return; }
  const list = t.closest?.("[data-keys]");
  if (list && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const all = [...list.querySelectorAll("button")], next = all[all.indexOf(t) + (e.key === "ArrowDown" ? 1 : -1)];
    if (!next) return;
    next.focus();
    if (list.dataset.keys === "select") el.doAction(next.dataset.action, next.dataset.id);
  }
}

/** Drag the edge of the tree. */
export function wbPointer(el, e) {
  if (!e.target.closest?.("[data-split]")) return;
  e.preventDefault();
  const tree = el.shadowRoot.querySelector(".tree"), start = e.clientX, width = tree.getBoundingClientRect().width;
  const move = ev => { el.ui.tree = Math.round(Math.min(480, Math.max(190, width + ev.clientX - start))); tree.style.width = el.ui.tree + "px"; };
  const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); saveUi(el); };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
}

/* ---------------------------------------------------------------- views */

export function topBar(el, h) {
  const { esc } = h;
  const icon = (a, text, title, off, cls = "") => `<button class="icon ${cls}" data-action="${a}" title="${title}" aria-label="${title}"${off ? " disabled" : ""}>${text}</button>`;
  const crumbs = [];
  if (el.view === "editor" && el.draft) {
    const t = el.template();
    crumbs.push('<button class="crumb" data-action="nav" data-id="manager">Equipment</button>', `<span class="wide">${esc(FAMILY_NAME[t.family])}</span>`, `<button class="crumb" data-action="section" data-id="overview">${esc(el.draft.name || "New equipment")}</button>`);
    if (el.section !== "overview") crumbs.push(`<b>${esc(SECTIONS.find(s => s[0] === el.section)?.[1])}</b>`);
  } else crumbs.push(`<b>${esc((TOOLS.find(t => t[0] === el.view) || ["", "Template test bench"])[1])}</b>`);
  const edit = el.view === "editor";
  return '<header class="topbar">' + icon("ha-menu", "☰", "Home Assistant menu", false, "phone") + icon("tree-toggle", "◧", "Show or hide the equipment tree") +
    '<h1 class="wide">BMS Equipment Builder</h1>' + icon("go-back", "←", "Back", !el.trail.length) +
    '<nav class="crumbs" aria-label="You are here">' + crumbs.join('<i>›</i>') + '</nav><span class="grow"></span>' +
    (edit ? icon("undo", "↶", "Undo (Ctrl+Z)", !el.history.past.length) + icon("redo", "↷", "Redo (Ctrl+Y)", !el.history.future.length) : "") +
    '<button class="findbtn" data-action="find-open" title="Find equipment or point"><svg class="phone" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 15 15"/></svg><span>Find equipment or point</span><kbd>/</kbd></button>' + icon("help", "?", "Help and shortcuts") + '</header>';
}

export function tree(el, h) {
  const { esc } = h, q = el.treeQuery || "";
  const groups = treeGroups(el.items, el.catalog.templates, q);
  const active = el.view === "editor" ? el.draft?.id : null;
  const fresh = el.draft && !el.draft.revision;
  const row = x => {
    const s = equipmentStatus(x), r = x.readiness || {}, mine = el.draft?.id === x.id && el.draft.revision;
    return `<button class="node${x.id === active ? " active" : ""}" data-action="open" data-id="${esc(x.id)}"${x.id === active ? ' aria-current="true"' : ""}><i class="dot ${s.level}" title="${esc(s.text)}"></i><span>${esc(x.name)}</span>` +
      (mine && el.dirty() ? '<em class="unsaved" title="Unsaved changes">●</em>' : "") + `<small>${r.mapped || 0}/${r.total || 0}</small></button>`;
  };
  return `<aside class="tree${el.drawer ? " open" : ""}" style="width:${Number(el.ui.tree) || 270}px" aria-label="Equipment tree"><div class="tree-head">` +
    `<input type="search" data-field="wb:tree" value="${esc(q)}" placeholder="Filter equipment" aria-label="Filter equipment"><button class="btn primary small" data-action="new" title="New equipment">+ New</button></div>` +
    '<div class="tree-list" data-scroll="tree" data-keys="focus">' +
    (fresh ? `<button class="node${el.view === "editor" ? " active" : ""}" data-action="resume"><i class="dot amber"></i><span>${esc(el.draft.name || "New equipment")}</span><em class="unsaved">not saved</em></button>` : "") +
    (groups.length ? groups.map(g => {
      const shut = !q && el.ui.groups[g.family];
      const worst = ["danger", "amber"].find(l => g.items.some(x => equipmentStatus(x).level === l)) || "";
      return `<button class="group" data-action="tree-group" data-id="${esc(g.family)}" aria-expanded="${!shut}"><b>${shut ? "▸" : "▾"}</b><span>${esc(FAMILY_NAME[g.family] || g.family)}</span>${shut && worst ? `<i class="dot ${worst}"></i>` : ""}<small>${g.items.length}</small></button>` + (shut ? "" : g.items.map(row).join(""));
    }).join("") : `<p class="sub pad">${q ? "Nothing matches this filter." : "No equipment yet. Press + New to start."}</p>`) +
    ((el.systems || []).length && !q ? '<div class="group flat"><span>Systems</span></div>' + el.systems.map(s => `<button class="node" data-action="sys-load" data-id="${esc(s.id)}"><i class="dot gray"></i><span>${esc(s.name)}</span><small>${s.members.length}</small></button>`).join("") : "") +
    '</div><nav class="tree-foot">' + TOOLS.map(([id, label]) => `<button class="node${el.view === id ? " active" : ""}" data-action="nav" data-id="${id}"><span>${label}</span></button>`).join("") + '</nav></aside><div class="split-bar" data-split title="Drag to resize"></div>';
}

const pct = (a, b) => Math.round((100 * a) / Math.max(1, b));

export function home(el, h) {
  const { esc, button, tag } = h, filter = el.itemFilter || "all";
  const list = filterItems(el.items, filter);
  const chips = ITEM_FILTERS.map(([id, label]) => [id, label, filterItems(el.items, id).length]).filter(([id, , n]) => n || id === "all" || id === filter);
  return '<div class="title-row"><div><h2>Equipment Manager</h2><p class="sub">Choose an equipment to see what is left to do.</p></div><div class="actions">' + button("+ New equipment", "new", "primary") + button("Find points for all", "suggest-all", "") +
    menu("More", [["Import equipment", "import"], ["Download inventory backup", "backup"], ["Points schedule (CSV)", "points-csv"], ["Refresh", "refresh"]], h) + '</div></div>' +
    (el.quarantined || []).map(x => '<div class="info warn">Quarantined: ' + esc(x.id) + (x.reason ? ' · ' + esc(x.reason) : '') + ' ' + button("Delete", "delete", "small light", x.id) + '</div>').join("") +
    (el.items.length ? '<div class="filters">' + chips.map(([id, label, n]) => `<button class="${filter === id ? "active" : ""}" data-action="item-filter" data-id="${id}"><span>${label}</span><b>${n}</b></button>`).join("") + '<span class="grow"></span>' +
      ((el.sysSel || []).length ? button("System view (" + el.sysSel.length + ")", "sys-open", "small", "", el.sysSel.length < 2) : '<span class="sub">Tick two or more to draw them as one system.</span>') + '</div>' : "") +
    (list.length ? '<div class="eq-list">' + list.map(x => {
      const s = equipmentStatus(x), r = x.readiness;
      return `<div class="eq-row"><input type="checkbox" data-sys-select="${esc(x.id)}" aria-label="Select for system view"${(el.sysSel || []).includes(x.id) ? " checked" : ""}${x.archived ? " disabled" : ""}><button data-action="open" data-id="${esc(x.id)}"><span class="eq-name"><strong>${esc(x.name)}</strong><small>${esc(x.location || x.id)}</small></span><span class="eq-type">${esc(x.template_name)}</span><span class="eq-bar"><small>${r.mapped} / ${r.total}</small><span class="progress"><span style="width:${pct(r.mapped, r.total)}%"></span></span></span>${tag(s.text, s.level)}<b class="chev">›</b></button></div>`;
    }).join("") + '</div>' : el.items.length ? '<div class="empty"><h3>Nothing here</h3><p>No equipment matches this filter.</p></div>'
      : '<div class="empty"><h3>No equipment records yet</h3><p>Choose a type, give it a name and connect its points. Records are saved in Home Assistant.</p>' + button("Create first equipment", "new", "primary") + '</div>');
}

export function menu(label, entries, h) {
  return `<details class="menu"><summary class="btn">${label} ▾</summary><div>` + entries.map(([text, action, id = "", off = false, cls = ""]) => h.button(text, action, "light " + cls, id, off)).join("") + '</div></details>';
}

export function equipment(el, h) {
  const { esc, button, tag } = h, d = el.draft, t = el.template(), dirty = el.dirty();
  const item = el.items.find(x => x.id === d.id && d.revision);
  const s = item ? equipmentStatus(item) : { level: "amber", text: "Not saved yet" };
  const c = pointCounts(t, d, el._hass?.states);
  const badge = { points: c.missing + c.review + c.offline || "", checks: t.tests.filter(x => d.checks?.[x.id]?.result === "fail").length || "" };
  const body = { overview, points, drawing, live, checks, deliver, details }[el.section] || overview;
  return '<div class="eq-head"><div><h2>' + esc(d.name || "New equipment") + ' ' + tag(s.text, s.level) + '</h2><p class="sub"><span>' + esc(t.name) + '</span>' + (d.location ? ' · ' + esc(d.location) : '') + (d.revision ? ' · Revision ' + d.revision : '') + '</p></div><div class="actions">' +
    (dirty ? '<span class="unsaved">Unsaved changes</span>' + button("Discard", "discard", "light", "", el.busy) + button("Save", "save", "primary", "", el.busy) : d.revision ? '<span class="saved">✓ Saved</span>' : "") +
    (d.revision ? menu("More", [["Duplicate", "duplicate", d.id], ["Report", "report", d.id], ["Diagnostics", "insights", d.id], ["History", "history", d.id], ["BAS monitoring sheet", "bas-monitor", d.id], [d.archived ? "Restore" : "Archive", "archive", "", el.busy], ...(d.archived ? [["Delete", "delete", d.id, false, "danger"]] : [])], h) : "") + '</div></div>' +
    '<nav class="tabs" data-scroll="tabs">' + SECTIONS.map(([id, label]) => `<button class="${id === el.section ? "active" : ""}" data-action="section" data-id="${id}"${id === el.section ? ' aria-current="page"' : ""}><span>${esc(label)}</span>${badge[id] ? `<b>${badge[id]}</b>` : ""}</button>`).join("") + '</nav>' + body(el, h, t, d, item);
}

function overview(el, h, t, d, item) {
  const { esc, button, tag } = h, steps = el.steps(), next = steps.find(s => !s.done), done = steps.filter(s => s.done).length;
  const rows = t.points.filter(p => d.bindings[p.tag]?.entity_id).slice(0, 10);
  const i = item?.insights;
  return '<div class="grid split"><div class="panel"><h3>What is left to do</h3><div class="progress big"><span style="width:' + pct(done, steps.length) + '%"></span></div>' +
    (next ? `<div class="next"><div><small>Next step</small><strong>${esc(next.label)}</strong><span>${esc(next.detail)}</span></div>` + (next.action ? button("Save", next.action, "primary", "", el.busy) : button("Continue", "step-go", "primary", next.id)) + '</div>' : '<div class="info">Everything is done for this equipment.</div>') +
    '<ul class="steps-list">' + steps.map(s => `<li class="${s.done ? "done" : s === next ? "now" : ""}"><button data-action="step-go" data-id="${s.id}"><i>${s.done ? "✓" : ""}</i><span>${esc(s.label)}</span><small>${esc(s.detail)}</small></button></li>`).join("") + '</ul></div>' +
    '<div><div class="panel"><h3>Live values</h3>' + (rows.length ? '<dl class="values">' + rows.map(p => `<div><dt>${esc(p.label)}</dt><dd data-live="${esc(d.bindings[p.tag].entity_id)}">—</dd></div>`).join("") + '</dl>' : '<p class="sub">Values appear here when points are connected.</p>') + '</div>' +
    '<div class="panel"><h3>Diagnostics</h3>' + (i?.findings?.length ? '<ul class="list-clean">' + i.findings.map(f => '<li>' + tag(f.severity, f.severity === "critical" ? "danger" : f.severity === "warning" ? "amber" : "gray") + ' <b>' + esc(f.title) + '</b><br><span class="sub">' + esc(f.detail) + '</span></li>').join("") + '</ul>' : `<p class="sub">${item ? "No findings on the bound points." : "Diagnostics start after the first save."}</p>`) + '</div></div></div>';
}

function points(el, h, t, d) {
  const { esc, button } = h, states = el._hass?.states, filter = el.pointFilter || "all", c = pointCounts(t, d, states);
  const rows = filterPoints(t, d, states, filter, el.mappedSearch);
  const sure = (el.suggestions || []).filter(r => r.unique && !d.bindings[r.tag]?.entity_id && !d.not_applicable?.[r.tag]);
  const total = c.all - c.na;
  return '<div class="points"><div class="panel flush"><div class="bar"><div class="count"><b>' + (total - c.missing) + ' / ' + total + '</b><span>connected</span></div><div class="progress"><span style="width:' + pct(total - c.missing, total) + '%"></span></div>' +
    (sure.length ? button("Connect " + sure.length + (sure.length === 1 ? " sure match" : " sure matches"), "apply-suggestions", "primary small") : c.missing ? button("Find points", "find-points", "small", "", !d.id || !d.name) : "") +
    (c.review ? button("Confirm matching units", "units-check", "small", "", el.busy) : "") + '</div>' +
    '<div class="filters">' + POINT_FILTERS.filter(([id]) => c[id] || id === "all" || id === filter).map(([id, label]) => `<button class="${filter === id ? "active" : ""}" data-action="point-filter" data-id="${id}"><span>${label}</span><b>${c[id]}</b></button>`).join("") + `<input type="search" data-field="pointsearch" value="${esc(el.mappedSearch)}" placeholder="Find a point" aria-label="Find a point"></div>` +
    '<div class="point-list" data-scroll="points" data-keys="select">' + (rows.map(p => {
      const st = pointState(p, d, states), [text, cls] = STATE_TEXT[st], b = d.bindings[p.tag], hint = st === "missing" && (el.suggestions || []).find(r => r.tag === p.tag);
      return `<button data-action="point" data-id="${esc(p.tag)}" class="point-btn${p.tag === el.point ? " active" : ""}"><i class="dot ${cls}"></i><span class="p-name">${esc(p.label)}<small>${esc(p.tag)}</small></span>` +
        (b?.entity_id ? `<span class="p-live" data-live="${esc(b.entity_id)}">—</span>` : `<span class="p-live none">${hint ? "Match found" : ""}</span>`) + `<span class="p-state ${cls}">${text}</span></button>`;
    }).join("") || '<p class="sub pad">No point matches this filter.</p>') + '</div></div>' + inspector(el, h, t, d) + '</div>';
}

function inspector(el, h, t, d) {
  const { esc, button, field, input, textarea, select } = h, p = t.points.find(x => x.tag === el.point) || t.points[0];
  if (!p) return "";
  el.point = p.tag;
  const states = el._hass?.states, b = d.bindings[p.tag] || {}, st = pointState(p, d, states), na = d.not_applicable?.[p.tag];
  const live = b.entity_id && states?.[b.entity_id], liveUnit = live?.attributes?.unit_of_measurement || "";
  const picking = el.pick !== null || !bound(b);
  const role = { command: "Command (shown only, never sent)", setpoint: "Setpoint (shown only, never sent)", safety_feedback: "Independent safety", status: "Status", feedback: "Measured value" }[p.role] || p.role;
  let body = "";
  if (na !== undefined) body = '<div class="info">This equipment does not have this point. It does not count as missing.</div>' + field("Reason", `<input data-field="wb:na" value="${esc(na)}" maxlength="200">`) + button("It does have it", "na-off", "light");
  else {
    if (b.entity_id) body += `<div class="now-value"><strong data-live="${esc(b.entity_id)}">—</strong><span>${esc(live?.attributes?.friendly_name || b.entity_id)}</span><code>${esc(b.entity_id)}</code></div>`;
    if (picking) {
      const q = el.pick || "", used = Object.entries(d.bindings).filter(([tag, v]) => tag !== p.tag && v.entity_id).map(([, v]) => v.entity_id);
      const near = d.name + " " + d.id.replace(/_/g, " ");
      const sug = q ? [] : ((el.suggestions || []).find(r => r.tag === p.tag)?.candidates || []).slice(0, 4).map(e => ({ entity_id: e.entity_id, name: e.label || e.entity_id, unitOk: true, best: true }));
      const have = new Set(sug.map(e => e.entity_id));
      const list = [...sug, ...searchEntities(states, p, q, { used, near }).filter(e => !have.has(e.entity_id))].slice(0, 25);
      body += `<div class="field"><label>Where does this value come from?</label><input type="search" data-field="wb:pick" value="${esc(q)}" placeholder="Search by name, e.g. supply temp"${el.pick !== null ? " data-autofocus" : ""}></div><div class="picker" data-scroll="picker" data-keys="focus">` +
        (list.map(e => `<button data-action="pick-use" data-id="${esc(e.entity_id)}"><span>${esc(e.name)}<small>${esc(e.entity_id)}</small></span><span class="p-live" data-live="${esc(e.entity_id)}">—</span>${e.best ? '<em class="ok">Suggested</em>' : e.unitOk ? "" : '<em class="amber">Other unit</em>'}</button>`).join("") || `<p class="sub pad">${q ? "Nothing found with those words." : "Type a word of its name to search."}</p>`) + '</div>' +
        '<div class="actions">' + (bound(b) ? button("Cancel", "pick-close", "small light") : button("This equipment does not have it", "na-on", "small light")) + '</div>';
    } else {
      body += (p.engineering_unit ? `<label class="confirm ${b.unit_verified ? "yes" : ""}"><input type="checkbox" data-field="bind:unit_verified"${b.unit_verified ? " checked" : ""}><span>The value and its unit are correct</span></label>` : "") +
        (p.engineering_unit && live && sameUnit(liveUnit) !== sameUnit(p.engineering_unit) ? `<div class="info warn">Expected ${esc(p.engineering_unit)}, this entity gives ${esc(liveUnit || "no unit")}.</div>` : "") +
        (st === "offline" ? '<div class="info warn">This entity is not giving a value now.</div>' : "") +
        '<div class="actions">' + button("Change", "pick-open", "small") + button("Disconnect", "pick-clear", "small light") + '</div>';
    }
    const open = el.adv?.point, fields = el.catalog.protocols[b.protocol]?.fields || [];
    body += `<button class="more" data-action="adv" data-id="point" aria-expanded="${!!open}">${open ? "▾" : "▸"} <span>Protocol and notes</span></button>` + (open ? '<div class="form-grid">' + field("Protocol", select("bind:protocol", b.protocol || d.protocol, el.protocolOptions()), true) + fields.map(k => field(k.replace(/_/g, " "), input("bind:setting:" + k, b.settings?.[k] || ""))).join("") + field("Entity ID", input("bind:entity_id", b.entity_id || "", 'spellcheck="false"'), true) + field("Point notes", textarea("bind:notes", b.notes), true) + '</div>' : "");
  }
  const missing = pointCounts(t, d, states).missing;
  return `<aside class="panel inspector${el.pointOpen ? " open" : ""}"><div class="insp-head"><div><h3>${esc(p.label)}</h3><p class="sub"><code>${esc(p.tag)}</code> · <span>${esc(role)}</span>${p.engineering_unit ? " · " + esc(p.engineering_unit) : ""}</p></div><button class="icon phone" data-action="point-close" aria-label="Close" title="Close">×</button></div>` + body +
    (missing && st !== "missing" ? '<div class="insp-foot">' + button("Next missing point →", "point-next", "small") + '</div>' : "") + '</aside>';
}

function drawing(el, h, t, d) {
  const { esc, button } = h, g = el.drawing;
  if (!d.revision) return '<div class="empty"><h3>Save first to see the drawing</h3><p>The drawing is made from the saved equipment.</p>' + button("Save", "save", "primary", "", el.busy) + '</div>';
  if (g?.error) return '<div class="info warn" role="alert">' + esc(g.error) + '</div>' + button("Retry", "draw-retry", "primary");
  if (!g?.data) return '<div class="panel"><p class="sub">Preparing the drawing…</p></div>';
  const iso = !!g.data.isometric, live = !!liveCard(g.data);
  return '<div class="panel"><div class="title-row"><div><h3>Drawing</h3><p class="sub">' + (live ? "With live values, as the dashboard shows it." : "The P&ID is a preview; the dashboard adds the live values.") + (el.dirty() ? " Save to include your last changes." : "") + '</p></div><div class="actions">' +
    (iso && !live ? '<div class="seg">' + [["pid", "P&ID"], ["isometric", "Isometric"]].map(([id, label]) => `<button class="${(el.drawShow || "pid") === id ? "active" : ""}" data-action="draw-show" data-id="${id}">${esc(label)}</button>`).join("") + '</div>' : "") + button("Dashboard & files", "section", "", "deliver") + '</div></div>' +
    (live || (iso && el.drawShow === "isometric") ? '<div class="draw-slot" data-drawing></div>' : '<img class="pid-preview" alt="P&ID preview" src="' + esc(g.data.pid?.preview) + '">') + '</div>';
}

/** The page's own drawing card, when Home Assistant can build cards here; else null. */
function liveCard(data) {
  if (typeof window.loadCardHelpers !== "function") return null;
  const kinds = ["custom:bms-pid-switch-card", "picture-elements", "custom:floorplan-card"];
  const walk = cards => { for (const c of cards || []) { if (kinds.includes(c.type)) return c; const f = walk(c.cards); if (f) return f; } return null; };
  for (const v of data.config?.views || []) { const f = walk(v.cards) || walk((v.sections || []).flatMap(s => s.cards || [])); if (f) return f; }
  return null;
}

/** Put the live drawing in its place. The card is kept between redraws of the panel. */
export async function mountDrawing(el) {
  const slot = el.shadowRoot.querySelector("[data-drawing]"), g = el.drawing;
  if (!slot || !g?.data) return;
  const config = liveCard(g.data), kind = config ? "page" : "isometric";
  if (g.node && g.kind === kind) { slot.replaceChildren(g.node); g.node.hass = el._hass; return; }
  if (g.kind === kind) return; // being built
  g.kind = kind;
  let node;
  if (config) { try { node = (await window.loadCardHelpers()).createCardElement(config); } catch { node = null; } }
  else if (customElements.get(g.data.isometric.type.slice(7))) { node = document.createElement(g.data.isometric.type.slice(7)); node.setConfig(g.data.isometric); }
  if (!node) return;
  node.hass = el._hass; g.node = node;
  el.shadowRoot.querySelector("[data-drawing]")?.replaceChildren(node);
}

function live(el, h, t, d) {
  const { esc } = h, rows = new Map((d.monitor_entities || []).map(e => [e.entity_id, e.label || e.entity_id]));
  for (const p of t.points) { const id = d.bindings[p.tag]?.entity_id; if (id && !rows.has(id)) rows.set(id, p.label); }
  const link = /^\/[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*$/.test(d.dashboard_url || "") ? '<a class="btn light" href="' + esc(d.dashboard_url) + '">Open existing dashboard</a>' : "";
  return '<div class="panel flush"><div class="title-row pad"><div><h3>Live values</h3><p class="sub">Read only. Values come from Home Assistant.</p></div>' + link + '</div>' + (rows.size ? '<div class="table-wrap"><table><thead><tr><th>Point</th><th>State</th><th>Updated</th></tr></thead><tbody>' + [...rows].map(([id, label]) => '<tr><td>' + esc(label) + '<br><span class="mono">' + esc(id) + '</span></td><td class="big-live" data-live="' + esc(id) + '">—</td><td data-updated="' + esc(id) + '">—</td></tr>').join("") + '</tbody></table></div>' : '<p class="sub pad">Values appear here when points are connected.</p>') + '</div>';
}

function checks(el, h, t, d) {
  const { esc, button, input } = h;
  return '<div class="grid split"><div class="panel"><h3>Field checks</h3><p class="sub">Record what you proved in the field. Results are never guessed.</p>' + t.tests.map(x => {
    const r = d.checks[x.id] || { result: "pending", evidence: "" };
    return '<div class="check"><p>' + esc(x.description) + '</p><div class="seg" role="group">' + [["pending", "Pending"], ["pass", "Pass"], ["fail", "Fail"]].map(([v, l]) => `<button class="${r.result === v ? "active " + v : ""}" aria-pressed="${r.result === v}" data-action="check-set" data-id="${esc(x.id)}|${v}">${l}</button>`).join("") + '</div>' + input("test:" + x.id + ":evidence", r.evidence, 'placeholder="Evidence / reference" aria-label="Evidence / reference"') + button("Use live values", "capture-evidence", "small light", x.id) + '</div>';
  }).join("") + '</div><div><div class="panel"><h3>Sequence of operation</h3><p>' + esc(t.sequence) + '</p><h4>Logic references</h4><div class="chips">' + t.logic.map(id => '<button class="logic-btn" data-action="logic" data-id="' + esc(id) + '">' + esc(el.catalog.blocks[id]?.label || id) + '</button>').join("") + '</div><p>' + button("Build template BAS test bench", "template-bench", "small") + '</p></div>' + el.reviewPlans(t) + '</div></div>';
}

function deliver(el, h, t, d) {
  const { esc, button } = h, off = !d.revision || el.busy, v = el.validation, path = "/bms-eq-" + d.id.replaceAll("_", "-");
  const made = el.hasDashboard();
  return (!d.revision || el.dirty() ? '<div class="info warn inline"><span>These use the last saved version of the equipment.</span>' + button("Save", "save", "primary small", "", el.busy) + '</div>' : "") +
    '<div class="grid split"><div><div class="panel"><h3>1 · Check the equipment</h3><p class="sub">Compares every connected point with its live entity. Nothing is changed.</p>' + button("Check now", "validate", "primary", "", el.busy) + (v && el.unverifiedMatches().length ? " " + button("Mark " + el.unverifiedMatches().length + " matching units as verified", "verify-units", "light", "", el.busy) : "") +
    (v ? '<div class="info">' + esc(v.status) + ' · ' + v.known_entities + ' existing HA entities · ' + v.issues.length + ' review items</div><ul class="list-clean">' + v.issues.slice(0, 24).map(x => `<li><button class="link" data-action="point-go" data-id="${esc(x.point)}">${esc(x.point)}</button> · <span>${esc(x.message)}</span></li>`).join("") + '</ul>' : "") + '</div>' +
    '<div class="panel"><h3>2 · Dashboard</h3><p class="sub">A monitoring page with drawing, trends and point list. You see it before it is created, and existing dashboards are never replaced.</p><div class="actions">' + (made ? '<a class="btn primary" href="' + esc(path) + '/overview">Open generated dashboard</a>' : button("See and create dashboard", "publish-dashboard", "primary", "", off)) + '</div></div></div>' +
    '<div class="panel"><h3>3 · Files</h3><ul class="files">' + [["Engineering package (ZIP)", "Points, sequence, checks, YAML and drawing", "export", d.id], ["Report", "One page to print or send", "report", d.id], ["Dashboard file (JSON)", "To paste in another Home Assistant", "download-dashboard", ""], ["BAS monitoring sheet", "Saved as a draft in BAS Wire Sheet; it does not run", "bas-monitor", d.id]].map(([a, b, act, id]) => `<li><div><strong>${esc(a)}</strong><small>${esc(b)}</small></div>` + button(act === "bas-monitor" ? "Create" : "Download", act, "small", id, off) + '</li>').join("") + '</ul></div></div>';
}

function details(el, h, t, d) {
  const { esc, field, input, select, textarea } = h, fixed = d.revision ? "disabled" : "", c = d.controller, open = el.adv?.details;
  return '<div class="panel narrow"><h3>Details</h3><div class="form-grid">' + field("Equipment name", input("name", d.name, 'placeholder="e.g. HX-001" maxlength="120"')) + field("Location", input("location", d.location, 'placeholder="Lab or project area"')) +
    field("Equipment type", select("template_id", d.template_id, el.catalog.templates.map(x => [x.id, x.name]), fixed)) + field("Equipment ID", input("id", d.id, 'placeholder="hx_001" maxlength="48" ' + fixed)) + field("Engineering notes", textarea("notes", d.notes), true) + '</div>' +
    (fixed ? '<p class="small-print">The type and the ID are fixed after the first save. Use More › Duplicate to start another one.</p>' : "") +
    `<button class="more" data-action="adv" data-id="details" aria-expanded="${!!open}">${open ? "▾" : "▸"} <span>Controller and record</span></button>` +
    (open ? '<div class="form-grid">' + field("Default protocol", select("protocol", d.protocol, el.protocolOptions())) + field("Controller model", input("controller:model", c.model, 'placeholder="Controller family / model"')) + field("Controller reference", input("controller:reference", c.reference, 'placeholder="Asset or controller reference"')) + field("Lab endpoint (optional)", input("controller:endpoint", c.endpoint, 'placeholder="Approved lab endpoint only"')) + field("Record type", select("lifecycle", d.lifecycle || "draft", [["draft", "Engineering draft"], ["existing", "Existing equipment"]])) + field("Existing dashboard path", input("dashboard_url", d.dashboard_url || "", 'placeholder="/lovelace/equipment"')) + '</div>' : "") + '</div>';
}

/** Dialogs of the workbench; empty text when none is open. */
export function dialogs(el, h) {
  const { esc, button, field } = h;
  const box = (html, cls = "") => '<div class="modal-cover"><div class="modal ' + cls + '" role="dialog" aria-modal="true">' + html + '</div></div>';
  if (el.leaving) return box('<h3>Save your changes?</h3><p>' + esc(el.draft?.name || "New equipment") + ' · <span>has changes that are not saved.</span></p><div class="actions">' + button("Keep editing", "leave-stay", "light") + button("Discard", "leave-discard", "light danger") + button("Save", "leave-save", "primary", "", el.busy) + '</div>');
  if (el.find) {
    const list = findResults(el.items, el.catalog.templates, el.find.q);
    return box(`<input type="search" data-field="wb:find" data-autofocus value="${esc(el.find.q)}" placeholder="Equipment, point or entity" aria-label="Find"><div class="results-list">` + (list.map((r, i) => `<button class="${i === el.find.i ? "active" : ""}" data-action="find-go" data-id="${i}"><span>${esc(r.label)}<small>${esc(r.note)}</small></span><em>${r.kind}</em></button>`).join("") || '<p class="sub pad">Nothing found with those words.</p>') + '</div><div class="actions"><span class="sub">↑ ↓ to choose, Enter to open</span><span class="grow"></span>' + button("Close", "find-close", "small light") + '</div>', "find");
  }
  if (el.wizard) {
    const w = el.wizard, t = el.catalog.templates.find(x => x.id === w.template);
    if (!t) {
      const words = plain(w.q).split(" ").filter(Boolean), groups = new Map();
      for (const x of el.catalog.templates) if (words.every(k => plain(x.name + " " + FAMILY_NAME[x.family]).includes(k))) groups.set(x.family, [...(groups.get(x.family) || []), x]);
      return box('<h3>New equipment</h3><p class="sub">1 of 2 · What is it?</p>' + `<input type="search" data-field="wb:wiz-q" data-autofocus value="${esc(w.q)}" placeholder="Search, e.g. pump" aria-label="Search equipment type"><div class="types" data-scroll="types">` + ([...groups].map(([f, l]) => `<h4>${esc(FAMILY_NAME[f] || f)}</h4><div>` + l.map(x => `<button data-action="wiz-type" data-id="${esc(x.id)}"><strong>${esc(x.name)}</strong><small>${x.points.length} points</small></button>`).join("") + '</div>').join("") || '<p class="sub pad">Nothing found with those words.</p>') + '</div><div class="actions">' + button("Cancel", "wiz-close", "light") + '</div>', "wide");
    }
    const id = w.id || freeId(w.name, el.items, el.slug);
    return box('<h3>New equipment</h3><p class="sub"><span>2 of 2</span> · <span>' + esc(t.name) + '</span></p>' + field("Equipment name", `<input data-field="wb:wiz-name" data-autofocus value="${esc(w.name)}" maxlength="120" placeholder="e.g. HX-001">`) + field("Location", `<input data-field="wb:wiz-location" value="${esc(w.location)}" maxlength="120" placeholder="Lab or project area">`) + (id ? '<p class="small-print"><span>Its ID will be</span> <code>' + esc(id) + '</code></p>' : "") + '<div class="actions">' + button("Previous", "wiz-back", "light") + '<span class="grow"></span>' + button("Cancel", "wiz-close", "light") + button("Continue to points", "wiz-create", "primary", "", !w.name.trim() || !id) + '</div>');
  }
  if (el.help) return box('<h3>Help and shortcuts</h3><ol class="help"><li>Choose the equipment in the tree on the left.</li><li>Its first page tells you the next step. Press Continue.</li><li>In Points, choose a row and pick where its value comes from.</li><li>Save, then create the dashboard.</li></ol><dl class="keys">' + [["/", "Find equipment or point"], ["Ctrl+S", "Save"], ["Ctrl+Z", "Undo"], ["Ctrl+Y", "Redo"], ["↑ ↓", "Move in a list"], ["Esc", "Close"]].map(([k, v]) => `<div><dt><kbd>${k}</kbd></dt><dd>${v}</dd></div>`).join("") + '</dl><h4>Status colors</h4><p class="legend"><span><i class="dot ok"></i>Ready</span><span><i class="dot amber"></i>Warning</span><span><i class="dot danger"></i>Problem</span><span><i class="dot gray"></i>Points missing</span></p><p class="small-print">This panel never commands equipment.</p><div class="actions">' + button("Close", "help", "primary") + '</div>');
  return "";
}
