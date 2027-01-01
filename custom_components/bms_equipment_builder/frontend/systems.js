// System views and P&ID review for the BMS Equipment Builder panel.
// The panel creates new dashboards (never overwrites) after explicit
// confirmation, and a connection between equipment exists only when the administrator
// confirmed it.

const MEDIUM_FAMILY = {water: "water", hot_water: "water", chilled_water: "water", condenser_water: "water", steam: "steam", condensate: "condensate", air: "air", signal: "signal"};
const MEDIUM_LABEL = {water: "Water", hot_water: "Hot water", chilled_water: "Chilled water", condenser_water: "Condenser water", steam: "Steam", condensate: "Condensate", air: "Air", signal: "Signal"};
const STATUS_LABEL = {verified: "On drawing · verified", accepted: "On drawing · accepted", template: "On generated drawing", candidate: "Needs review", unplaced: "Not on drawing", unmapped: "Unmapped"};

export function newSystem(members) {
  return {id: "", name: "", members: [...members], connections: [], revision: 0, preview: null, accepted: {}, from: "", to: "", confirm: false, creating: false};
}

function portsOf(el, eid) {
  const comp = el.sys?.preview?.composition?.find(c => c.id === eid);
  return comp ? comp.ports : [];
}

function nameOf(el, eid) {
  return el.items.find(x => x.id === eid)?.name || eid;
}

export function selectionCell(el, x, esc) {
  const on = (el.sysSel || []).includes(x.id);
  return '<td><input type="checkbox" data-sys-select="' + esc(x.id) + '" aria-label="Select for system view"' + (on ? " checked" : "") + (x.archived ? " disabled" : "") + '></td>';
}

export function systemsSection(el, h) {
  const list = el.systems || [];
  if (!list.length) return "";
  return '<h3 class="section-title">Systems</h3><div class="table-wrap"><table><thead><tr><th>System</th><th>Equipment</th><th>Connections</th><th>Actions</th></tr></thead><tbody>' +
    list.map(s => '<tr><td><strong>' + h.esc(s.name) + '</strong><br><span class="mono">' + h.esc(s.id) + '</span></td><td>' + h.esc(s.members.map(m => nameOf(el, m)).join(" → ")) + '</td><td>' + s.connections.length + '</td><td><div class="actions">' + h.button("Open", "sys-load", "small", s.id) + h.button("Delete", "sys-delete", "small light", s.id) + '</div></td></tr>').join("") +
    '</tbody></table></div>';
}

function reviewList(pidInfo, eid, accepted, h) {
  if (!pidInfo) return "";
  const rows = pidInfo.review.filter(r => r.status !== "template" && r.status !== "verified");
  const counts = {};
  for (const r of pidInfo.review) counts[r.status] = (counts[r.status] || 0) + 1;
  const summary = Object.entries(counts).map(([k, v]) => v + " " + (STATUS_LABEL[k] || k)).join(" · ");
  return '<p class="sub">' + (pidInfo.source ? 'Drawing reused from <a href="' + h.esc(pidInfo.source.link) + '" target="_top">' + h.esc(pidInfo.source.title) + '</a> (original view)' : "Generated P&ID from the template") + ' · ' + h.esc(summary) + '</p>' +
    (rows.length ? '<ul class="list-clean">' + rows.map(r => '<li>' + (r.status === "candidate" || r.status === "accepted" ? '<label><input type="checkbox" data-pid-accept="' + h.esc(r.tag) + '" data-pid-eq="' + h.esc(eid) + '"' + ((accepted || []).includes(r.tag) ? " checked" : "") + '> ' : "") + '<span class="mono">' + h.esc(r.tag) + '</span> · ' + h.esc(r.label) + (r.entity_id ? ' · <span class="mono">' + h.esc(r.entity_id) + '</span>' : "") + ' · ' + h.esc(STATUS_LABEL[r.status] || r.status) + (r.element ? ' · element ' + h.esc(r.element) : "") + (r.status === "candidate" || r.status === "accepted" ? '</label>' : "") + '</li>').join("") + '</ul>' : "");
}

export function pidPreview(el, d, h) {
  if (!d?.pid) return "";
  return '<img class="pid-preview" alt="P&ID preview" src="' + h.esc(d.pid.preview) + '">' +
    (d.isometric ? '<p class="sub"><strong>Isometric drawing</strong> · the page has a selector for both</p><div class="pid-preview" data-isometric></div>' : "") +
    '<p class="sub">Green: value placed on a verified symbol. Amber: the existing view links this symbol to several entities; tick it only if you confirm the association. Blue: generated drawing.</p>' +
    reviewList(d.pid, d.equipment_id, el.pidAccepted || [], h);
}

/** Put the live isometric card in the preview (the page is rendered as HTML text). */
export function mountIsometric(root, d, hass) {
  const slot = root.querySelector("[data-isometric]");
  if (!slot || !d?.isometric || !customElements.get(d.isometric.type.slice(7))) return;
  const card = document.createElement(d.isometric.type.slice(7));
  card.setConfig(d.isometric);
  card.hass = hass;
  slot.replaceChildren(card);
}

export function controlNotice(operable, h) {
  return operable
    ? '<div class="info warn">' + h.esc("Operable controls are enabled. Where mapped and permitted, this dashboard may include controls, setpoints and alarm reset actions. Protected points and locked equipment remain read-only.") + '</div>'
    : '<p class="sub">' + h.esc("Monitoring only. No operable controls.") + '</p>';
}

export function systemModal(el, h) {
  const s = el.sys;
  if (!s) return "";
  const members = s.members.map((m, i) => '<li><strong>' + (i + 1) + '. ' + h.esc(nameOf(el, m)) + '</strong> <span class="mono">' + h.esc(m) + '</span> ' + h.button("↑", "sys-up", "small light", String(i), i === 0) + h.button("↓", "sys-down", "small light", String(i), i === s.members.length - 1) + h.button("Remove", "sys-remove", "small light", String(i), s.members.length <= 2) + '</li>').join("");
  const outs = [], ins = [];
  for (const m of s.members) for (const p of portsOf(el, m)) (p.direction === "out" ? outs : ins).push({m, p});
  const fromPort = outs.find(o => o.m + "|" + o.p.id === s.from)?.p;
  const insOk = fromPort ? ins.filter(i => MEDIUM_FAMILY[i.p.medium] === MEDIUM_FAMILY[fromPort.medium] && i.m !== s.from.split("|")[0]) : [];
  const opt = (o, sel) => '<option value="' + h.esc(o.m + "|" + o.p.id) + '"' + (sel === o.m + "|" + o.p.id ? " selected" : "") + '>' + h.esc(nameOf(el, o.m) + " · " + o.p.label + " (" + MEDIUM_LABEL[o.p.medium] + ")") + '</option>';
  const conns = s.connections.map((c, i) => '<li>' + h.esc(nameOf(el, c.from.equipment)) + ' · ' + h.esc(c.from.port) + ' → ' + h.esc(nameOf(el, c.to.equipment)) + ' · ' + h.esc(c.to.port) + ' <span class="sub">(' + h.esc(MEDIUM_LABEL[c.medium] || c.medium) + ', confirmed)</span> ' + h.button("Remove", "sys-conn-remove", "small light", String(i)) + '</li>').join("");
  const p = s.preview;
  const addForm = p ? '<div class="sys-add"><select data-sys-field="from"><option value="">From outlet…</option>' + outs.map(o => opt(o, s.from)).join("") + '</select><select data-sys-field="to"' + (fromPort ? "" : " disabled") + '><option value="">To inlet (same medium)…</option>' + insOk.map(o => opt(o, s.to)).join("") + '</select><label class="confirm"><input type="checkbox" data-sys-field="confirm"' + (s.confirm ? " checked" : "") + '> I confirm this connection exists. It is not inferred from names, location or selection.</label>' + h.button("Add connection", "sys-conn-add", "light", "", !(s.from && s.to && s.confirm)) + '</div>' : '<p class="sub">Preview first to choose ports.</p>';
  const comp = p ? '<h4>Composition</h4><ul class="list-clean">' + p.composition.map(c => '<li><strong>' + h.esc(c.name) + '</strong> · ' + h.esc(c.template) + ' · ' + c.mapped + '/' + c.points + ' points mapped</li>').join("") + '</ul><img class="pid-preview" alt="System overview" src="' + h.esc(p.overview) + '">' + s.members.map(m => '<details><summary>' + h.esc(nameOf(el, m)) + ' · P&ID</summary><img class="pid-preview" alt="P&ID preview" src="' + h.esc(p.pid[m]?.preview || "") + '">' + reviewList(p.pid[m], m, s.accepted[m], h) + '</details>').join("") : "";
  const confirmCreate = s.creating && p ? '<div class="info warn">Create the new dashboard <span class="mono">/' + h.esc(p.url_path) + '</span> with an overview tab and ' + s.members.length + ' equipment tabs? Existing dashboards are never overwritten.</div>' + controlNotice(p.operable, h) + '<div class="actions">' + h.button("Cancel", "sys-create-cancel", "light") + h.button("Create dashboard", "sys-create-confirm", "primary", "", el.busy) + '</div>' : "";
  return '<div class="modal-cover"><div class="modal wide"><h3>System view</h3><p class="sub">Monitoring dashboard with an overview and one tab per equipment. Equipment stays grouped until you confirm how it is connected.</p>' +
    '<div class="grid two">' + h.field("System ID", '<input data-sys-field="id" value="' + h.esc(s.id) + '" placeholder="e.g. heating_plant"' + (s.revision ? " disabled" : "") + '>') + h.field("System name", '<input data-sys-field="name" value="' + h.esc(s.name) + '" placeholder="e.g. Heating plant">') + '</div>' +
    '<h4>Equipment order</h4><ol class="list-clean">' + members + '</ol>' +
    '<h4>Confirmed connections</h4>' + (conns ? '<ul class="list-clean">' + conns + '</ul>' : '<p class="sub">None. The dashboard shows the equipment grouped.</p>') + addForm +
    comp + confirmCreate +
    '<div class="actions">' + h.button("Close", "sys-close", "light") + h.button("Preview", "sys-preview", "light", "", el.busy) + h.button("Save system", "sys-save", "light", "", el.busy || !p) + h.button("Create dashboard…", "sys-create", "primary", "", el.busy || !p) + '</div></div></div>';
}

export async function createDashboard(el, d, firstPath) {
  const ws = p => el._hass.callWS(p);
  const list = await ws({type: "lovelace/dashboards/list"});
  if (list.some(x => x.url_path === d.url_path) || el._hass.panels?.[d.url_path]) throw new Error("Dashboard path already exists. No existing dashboard was overwritten.");
  await ws({type: "lovelace/dashboards/create", url_path: d.url_path, title: d.title, icon: "mdi:sitemap", show_in_sidebar: false, require_admin: true, mode: "storage"});
  try {
    await ws({type: "lovelace/config/save", url_path: d.url_path, config: d.config});
    const check = await ws({type: "lovelace/config", url_path: d.url_path});
    if (!check?.views?.length) throw new Error("Dashboard config could not be verified");
  } catch (e) {
    throw new Error("Dashboard entry created, but configuration could not be verified. Inspect it in Settings > Dashboards; no retry or overwrite was attempted. " + e.message);
  }
  return "/" + d.url_path + "/" + firstPath;
}

function payload(s) {
  return {id: s.id, name: s.name, members: s.members, connections: s.connections};
}

// Returns true when the action belongs to this module.
export async function systemAction(el, a, id) {
  if (!a.startsWith("sys-")) return false;
  const s = el.sys;
  const move = (i, d) => { const m = s.members; [m[i], m[i + d]] = [m[i + d], m[i]]; s.preview = null; };
  if (a === "sys-open") { if ((el.sysSel || []).length < 2) throw new Error("Select at least two saved equipment"); el.sys = newSystem(el.sysSel); el.render(); return true; }
  if (a === "sys-close") { el.sys = null; el.render(); return true; }
  if (a === "sys-up") { move(+id, -1); el.render(); return true; }
  if (a === "sys-down") { move(+id, 1); el.render(); return true; }
  if (a === "sys-remove") { const gone = s.members.splice(+id, 1)[0]; s.connections = s.connections.filter(c => c.from.equipment !== gone && c.to.equipment !== gone); s.preview = null; el.render(); return true; }
  if (a === "sys-conn-remove") { s.connections.splice(+id, 1); s.preview = null; el.render(); return true; }
  if (a === "sys-conn-add") {
    if (!s.confirm) throw new Error("Confirm the connection first");
    const [fe, fp] = s.from.split("|"), [te, tp] = s.to.split("|");
    const port = portsOf(el, fe).find(p => p.id === fp);
    s.connections.push({from: {equipment: fe, port: fp}, to: {equipment: te, port: tp}, medium: port.medium, confirmed: true});
    s.from = ""; s.to = ""; s.confirm = false;
    await el.act(async () => { s.preview = await el.call("system_preview", {system: payload(s), accepted: s.accepted}); });
    return true;
  }
  if (a === "sys-preview") { await el.act(async () => { s.preview = await el.call("system_preview", {system: payload(s), accepted: s.accepted}); el.message("Preview ready. Nothing was saved or created."); }); return true; }
  if (a === "sys-save") { await el.act(async () => { const saved = await el.call("system_save", {system: payload(s), expected_revision: s.revision}); s.revision = saved.revision; el.systems = (await el.call("systems")).systems; el.message("System saved (revision " + saved.revision + ")."); }); return true; }
  if (a === "sys-create") { if (!s.preview) throw new Error("Preview first"); s.creating = true; el.render(); return true; }
  if (a === "sys-create-cancel") { s.creating = false; el.render(); return true; }
  if (a === "sys-create-confirm") { await el.act(async () => { const prior = s.preview; s.preview = await el.call("system_preview", {system: payload(s), accepted: s.accepted}); if (Boolean(prior?.operable) !== Boolean(s.preview.operable)) { el.message("Control permissions changed. Review the refreshed preview before confirming."); return; } const path = await createDashboard(el, s.preview, "system"); s.creating = false; el.publishedDashboard = path; el.message("Created and verified system dashboard: " + path); }); return true; }
  if (a === "sys-load") { const saved = (el.systems || []).find(x => x.id === id); if (!saved) return true; el.sys = {...newSystem(saved.members), id: saved.id, name: saved.name, connections: saved.connections.map(c => ({...c})), revision: saved.revision}; await el.act(async () => { el.sys.preview = await el.call("system_preview", {system: payload(el.sys), accepted: {}}); }); return true; }
  if (a === "sys-delete") { const saved = (el.systems || []).find(x => x.id === id); if (!saved) return true; if (!el.confirmDelete || el.confirmDelete !== id) { el.confirmDelete = id; el.message("Press Delete again to remove system " + id + ". Dashboards already created are not touched."); el.render(); return true; } await el.act(async () => { await el.call("system_delete", {system_id: id, expected_revision: saved.revision}); el.confirmDelete = null; el.systems = (await el.call("systems")).systems; el.message("System deleted."); }); return true; }
  return false;
}

// Returns true when the change belongs to this module.
export function systemChange(el, e) {
  const t = e.target;
  if (t.dataset?.sysSelect) {
    const id = t.dataset.sysSelect, sel = el.sysSel || (el.sysSel = []);
    const i = sel.indexOf(id);
    if (t.checked && i < 0) sel.push(id);
    if (!t.checked && i >= 0) sel.splice(i, 1);
    if (e.type === "change") el.render();
    return true;
  }
  if (t.dataset?.pidAccept) {
    const tag = t.dataset.pidAccept, eid = t.dataset.pidEq;
    const list = el.sys ? (el.sys.accepted[eid] ||= []) : (el.pidAccepted ||= []);
    const i = list.indexOf(tag);
    if (t.checked && i < 0) list.push(tag);
    if (!t.checked && i >= 0) list.splice(i, 1);
    return true;
  }
  if (t.dataset?.sysField && el.sys) {
    const f = t.dataset.sysField;
    el.sys[f] = t.type === "checkbox" ? t.checked : t.value;
    if (f === "from") { el.sys.to = ""; el.sys.confirm = false; }
    if (f === "id" || f === "name") el.sys.preview = el.sys.preview && f === "name" ? el.sys.preview : null;
    if (e.type === "change" && f !== "id" && f !== "name") el.render();
    return true;
  }
  return false;
}
