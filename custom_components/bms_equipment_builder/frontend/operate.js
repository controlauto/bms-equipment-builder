// Operate mode for the BMS Equipment Builder panel: guarded writes and entity editing.
// Every write shows the current and the new value and waits for the operator's confirmation;
// the server applies the guardrails again (protection entities, locked equipment, limits).

const KIND_HELP = {binary: "On / off", number: "Number", select: "Option", button: "Press", position: "Position %", temperature: "Temperature"};

function current(el, item) {
  const s = el._hass?.states?.[item.entity_id];
  if (!s) return item.state;
  if (item.kind === "position") return s.attributes?.current_position ?? s.state;
  if (item.kind === "temperature") return s.attributes?.temperature ?? s.state;
  return s.state;
}

export async function openOperate(el, equipmentId, focusEntity) {
  const r = await el.call("operate_points", {equipment_id: equipmentId});
  el.op = {...r, focus: focusEntity || "", values: {}, confirm: null, edit: null};
  el.render();
}

function control(el, item, h) {
  const now = current(el, item);
  const id = h.esc(item.entity_id);
  if (item.kind === "binary") return h.button("Turn on", "op-ask", "small" + (now === "on" ? " light" : ""), item.entity_id + "|on", now === "on") + h.button("Turn off", "op-ask", "small" + (now === "off" ? " light" : ""), item.entity_id + "|off", now === "off");
  if (item.kind === "button") return h.button("Press", "op-ask", "small", item.entity_id + "|press");
  if (item.kind === "select") return '<select data-op-value="' + id + '">' + item.options.map(o => '<option' + (o === now ? " selected" : "") + '>' + h.esc(o) + '</option>').join("") + '</select>' + h.button("Set", "op-ask", "small", item.entity_id + "|set");
  const lim = (item.min != null ? ' min="' + h.esc(item.min) + '"' : "") + (item.max != null ? ' max="' + h.esc(item.max) + '"' : "") + (item.step != null ? ' step="' + h.esc(item.step) + '"' : ' step="any"');
  return '<input type="number" data-op-value="' + id + '" value="' + h.esc(el.op.values[item.entity_id] ?? now) + '"' + lim + ' style="width:110px">' + h.button("Set", "op-ask", "small", item.entity_id + "|set");
}

export function operateModal(el, h) {
  const o = el.op;
  if (!o) return "";
  const rows = o.points.map(p => '<tr' + (p.entity_id === o.focus ? ' class="focus"' : "") + '><td><strong>' + h.esc(p.label) + '</strong><br><span class="mono">' + h.esc(p.entity_id) + '</span></td><td>' + h.esc(current(el, p)) + (p.unit ? " " + h.esc(p.unit) : "") + (p.min != null || p.max != null ? '<br><span class="sub">' + h.esc(p.min ?? "") + ' … ' + h.esc(p.max ?? "") + '</span>' : "") + '</td><td>' + h.esc(KIND_HELP[p.kind] || p.kind) + '</td><td><div class="actions">' + control(el, p, h) + h.button("Edit entity", "op-edit", "small light", p.entity_id) + '</div></td></tr>').join("");
  let dialog = "";
  if (o.confirm) {
    const c = o.confirm;
    dialog = '<div class="info warn"><strong>Confirm write</strong><br>' + h.esc(c.label) + ' · <span class="mono">' + h.esc(c.entity_id) + '</span><br>' + h.esc(c.old) + ' → <strong>' + h.esc(c.newText) + '</strong></div><div class="actions">' + h.button("Cancel", "op-cancel", "light") + h.button("Confirm", "op-confirm", "primary", "", el.busy) + '</div>';
  }
  if (o.edit) {
    const e = o.edit, pv = e.preview;
    dialog = '<div class="info"><strong>Edit entity</strong> <span class="mono">' + h.esc(e.entity_id) + '</span></div>' +
      '<div class="grid two">' + h.field("New entity ID", '<input data-op-edit="new_entity_id" value="' + h.esc(e.new_entity_id || "") + '" placeholder="' + h.esc(e.entity_id) + '">') + h.field("Name", '<input data-op-edit="name" value="' + h.esc(e.name || "") + '" placeholder="Keep current name">') + '</div>' +
      (pv ? '<div class="info warn">Will update: ' + pv.records.length + ' equipment records, ' + pv.dashboards.length + ' dashboards, ' + pv.files.length + ' YAML files (each backed up first).' + (pv.files.length ? '<br>' + pv.files.map(f => h.esc(f.path) + ' (' + f.count + ')').join(", ") : "") + (pv.dashboards.length ? '<br>Dashboards: ' + pv.dashboards.map(d => h.esc(d.url_path)).join(", ") : "") + '<br>' + pv.not_edited.map(h.esc).join(" ") + '</div>' : "") +
      '<div class="actions">' + h.button("Cancel", "op-edit-cancel", "light") + h.button("Preview changes", "op-edit-preview", "light", "", el.busy) + h.button("Apply everywhere", "op-edit-apply", "primary", "", el.busy || (e.new_entity_id && e.new_entity_id !== e.entity_id && !pv)) + '</div>';
  }
  return '<div class="modal-cover"><div class="modal wide"><h3>Operate · ' + h.esc(o.equipment_id) + '</h3>' +
    (o.locked ? '<div class="info warn">This equipment is locked in the integration options. Nothing can be written.</div>' : '<p class="sub">Commands, setpoints and settings of this equipment. Safety, interlock and protection entities are never listed. Every write is confirmed and recorded.</p>') +
    dialog +
    (o.points.length ? '<div class="table-wrap"><table><thead><tr><th>Point</th><th>Now</th><th>Type</th><th>Change</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : '<p>No writable points.</p>') +
    '<div class="actions">' + h.button("Close", "op-close", "light") + '</div></div></div>';
}

export async function operateAction(el, a, id) {
  if (!a.startsWith("op-")) return false;
  const o = el.op;
  if (a === "op-open") { await el.act(async () => openOperate(el, id)); return true; }
  if (a === "op-close") { el.op = null; el.render(); return true; }
  if (a === "op-cancel") { o.confirm = null; el.render(); return true; }
  if (a === "op-ask") {
    const [entity, cmd] = id.split("|");
    const item = o.points.find(p => p.entity_id === entity);
    const value = cmd === "set" ? [...el.shadowRoot.querySelectorAll("[data-op-value]")].find(x => x.dataset.opValue === entity)?.value : null;
    if (cmd === "set" && (value === "" || value == null)) throw new Error("Enter a value");
    o.confirm = {entity_id: entity, label: item.label, command: cmd, value, old: String(current(el, item)) + (item.unit ? " " + item.unit : ""), newText: cmd === "set" ? value + (item.unit ? " " + item.unit : "") : cmd};
    o.edit = null; el.render(); return true;
  }
  if (a === "op-confirm") {
    const c = o.confirm;
    await el.act(async () => {
      const r = await el.call("write", {equipment_id: o.equipment_id, entity_id: c.entity_id, command: c.command, ...(c.command === "set" ? {value: c.value} : {})});
      o.confirm = null;
      el.message("Written: " + r.entity_id + " " + r.old + " → " + r.new);
      Object.assign(o, await el.call("operate_points", {equipment_id: o.equipment_id}));
    });
    return true;
  }
  if (a === "op-edit") { o.edit = {entity_id: id, new_entity_id: "", name: "", preview: null}; o.confirm = null; el.render(); return true; }
  if (a === "op-edit-cancel") { o.edit = null; el.render(); return true; }
  if (a === "op-edit-preview") {
    const e = o.edit;
    await el.act(async () => { e.preview = await el.call("entity_preview", {entity_id: e.entity_id, ...(e.new_entity_id ? {new_entity_id: e.new_entity_id} : {})}); });
    return true;
  }
  if (a === "op-edit-apply") {
    const e = o.edit;
    await el.act(async () => {
      const r = await el.call("entity_apply", {entity_id: e.entity_id, ...(e.new_entity_id && e.new_entity_id !== e.entity_id ? {new_entity_id: e.new_entity_id} : {}), ...(e.name ? {name: e.name} : {})});
      o.edit = null;
      el.message(r.renamed ? "Renamed to " + r.entity_id + ": " + r.records.length + " records, " + r.dashboards.length + " dashboards, " + r.files.length + " files updated" + (r.restart_recommended ? ". Restart Home Assistant to reload packages." : ".") : "Entity updated.");
      await el.refresh();
      Object.assign(o, await el.call("operate_points", {equipment_id: o.equipment_id}));
    });
    return true;
  }
  return false;
}

export function operateChange(el, e) {
  const t = e.target;
  if (!el.op) return false;
  if (t.dataset?.opValue) { el.op.values[t.dataset.opValue] = t.value; return true; }
  if (t.dataset?.opEdit && el.op.edit) { el.op.edit[t.dataset.opEdit] = t.value.trim(); if (t.dataset.opEdit === "new_entity_id") el.op.edit.preview = null; return true; }
  return false;
}

// Dashboards link here with ?operate=<equipment>&entity=<entity_id>.
export function operateFromUrl(el) {
  try {
    const q = new URLSearchParams(window.location.search);
    const eq = q.get("operate");
    if (eq && !el.op) openOperate(el, eq, q.get("entity") || "").catch(err => { el.message(err.message || String(err), true); el.render(); });
  } catch (e) { /* not in a browser location */ }
}
