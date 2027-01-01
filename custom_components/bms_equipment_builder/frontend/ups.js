// Choose an ESP32, prepare Builder-owned packages, paste the includes manually in ESPHome,
// install it there, and create the equipment with its page when it is connected.

const NETWORKS = [["keep", "Keep the network it has now"], ["waveshare_eth", "Ethernet · Waveshare ESP32-S3-ETH"]];

/** What the dialog offers for one device: code, install, page or nothing. */
export function stage(d) {
  if (!d) return "none";
  if (d.live) return "page";
  return { ready: "code", installed: "install" }[d.state] || "none";
}

const READ_ONLY = '<div class="info warn">Settings are shown read-only, because operable controls are off in the integration options or this equipment is locked.</div>';

const STATUS = {
  page: ["Connected", "ok"],
  code: ["Ready for the UPS code", "amber"],
  install: ["Install it in ESPHome", "amber"],
  none: ["Not available", "gray"],
};

const current = u => u.devices?.find(d => d.file === u.file);

async function load(el) {
  const r = await el.call("ups_devices");
  if (el.ups) el.ups.devices = r.devices;
}

async function preview(el) {
  const u = el.ups;
  u.preview = null;
  u.preview = await el.call("ups_code_preview", { file: u.file, network: u.network });
}

/** Connects every point of the new UPS, saves it and opens the preview of its page. */
async function create(el) {
  const u = el.ups, d = current(u), name = u.name.trim(), id = el.slug(name);
  if (!name || !/^[a-z]/.test(id)) throw new Error("Write a name for the equipment");
  if (el.items.some(x => x.id === id)) throw new Error("That equipment ID is already used");
  const from = { view: "manager" };
  el.newRecord("ups_sdu500");
  Object.assign(el.draft, { name, id, location: u.location.trim(), protocol: "esphome", lifecycle: "existing" });
  const units = {};
  for (const p of el.template().points) units[p.tag] = p.engineering_unit;
  const norm = x => String(x || "").replace(" ", "").toLowerCase();
  for (const [tag, entity_id] of Object.entries(d.bindings)) {
    const live = el._hass?.states?.[entity_id]?.attributes?.unit_of_measurement;
    el.draft.bindings[tag] = { protocol: "esphome", entity_id, settings: { device_name: d.name, point_name: entity_id.split(".")[1] }, unit_verified: norm(live) === norm(units[tag]), notes: "" };
  }
  el.draft.trend_points = ["INPUT_V", "OUTPUT_V", "LOAD_PCT", "BATT_CHARGE"];
  el.history.reset(el.draft);
  el.view = "editor"; el.section = "overview"; el.trail.push(from);
  await el.saveDraft();
  await el.refresh();
  el.ups = null;
}

export async function upsAction(el, a, id) {
  const open = () => { el.ups = { devices: null, file: "", network: "keep", name: "", location: "", preview: null, added: null }; };
  if (a === "ups-open") { el.wizard = null; open(); el.render(); await el.act(() => load(el)); return true; }
  const u = el.ups;
  if (!u) return a.startsWith("ups-");
  if (a === "ups-close") { el.ups = null; el.render(); return true; }
  if (a === "ups-refresh") {
    await el.act(async () => { await load(el); if (current(u) && !current(u).live) await preview(el); });
    return true;
  }
  if (a === "ups-back") { Object.assign(u, { file: "", preview: null, added: null }); el.render(); await el.act(() => load(el)); return true; }
  if (a === "ups-pick") {
    const d = u.devices.find(x => x.file === id);
    if (stage(d) === "none") return true;
    Object.assign(u, { file: id, network: "keep", preview: null, added: null, name: (d.label || d.name).toUpperCase().replace(/[_ ]+/g, "-") });
    if (!d.network) u.network = "waveshare_eth";
    el.render();
    if (!d.live) await el.act(() => preview(el));
    return true;
  }
  if (a === "ups-apply") {
    await el.act(async () => {
      if (!u.preview?.token) throw new Error("Look at the preview first");
      try { u.added = await el.call("ups_code_apply", { file: u.file, network: u.network, token: u.preview.token }); }
      catch (e) { await preview(el).catch(() => {}); throw e; }
      await load(el);
    });
    return true;
  }
  if (a === "ups-create") {
    await el.act(() => create(el));
    if (!el.error && !el.ups) await el.doAction("publish-dashboard");
    return true;
  }
  return false;
}

/** Returns true when the field belongs to this dialog. */
export function upsChange(el, e) {
  const key = e.target.dataset?.field, u = el.ups;
  if (!key?.startsWith("ups:") || !u) return false;
  const k = key.slice(4);
  u[k] = e.target.value;
  if (k === "network" && e.type === "change") { u.added = null; el.act(() => preview(el)); }
  else if (k === "name" && !e.isComposing) el.render();
  return true;
}

export function upsDialog(el, h) {
  const u = el.ups;
  if (!u) return "";
  const { esc, button, field, select, tag } = h;
  const box = (body, actions) => `<div class="modal-cover"><div class="modal wide" role="dialog" aria-modal="true"><h3>New UPS · SolaHD SDU500</h3>${body}<div class="actions">${actions}</div></div></div>`;
  const close = button("Close", "ups-close", "light"), back = button("Previous", "ups-back", "light", "", el.busy), gap = '<span class="grow"></span>';
  const d = current(u);
  if (!d) {
    const row = x => {
      const s = stage(x), [text, level] = STATUS[s];
      return `<button data-action="ups-pick" data-id="${esc(x.file)}"${s === "none" || el.busy ? " disabled" : ""}><span>${esc(x.label || x.name)}<small>${esc(s === "none" ? x.reason : x.file)}</small></span>${tag(text, level)}</button>`;
    };
    return box('<p class="sub">1 · Choose the ESP32. Add it in ESPHome first, by Wi-Fi or Ethernet. It must be an ESP32-S3.</p>' +
      (u.devices ? (u.devices.length ? `<div class="results-list" data-scroll="ups">${u.devices.map(row).join("")}</div>` : '<p class="sub pad">No ESPHome devices yet.</p>') : '<p class="sub pad">Reading the ESPHome devices…</p>'),
      close + gap + button("Refresh", "ups-refresh", "", "", el.busy));
  }
  const title = `<p class="sub"><b>${esc(d.label || d.name)}</b> · <code>${esc(d.file)}</code></p>`;
  if (stage(d) === "page") {
    return box(title + '<p>The UPS is connected. Give it a name to create the equipment and its page.</p>' +
      field("Equipment name", `<input data-field="ups:name" data-autofocus value="${esc(u.name)}" maxlength="60" placeholder="UPS-AHU412">`) +
      field("Location", `<input data-field="ups:location" value="${esc(u.location)}" maxlength="80" placeholder="Boiler Room">`) +
      '<p class="small-print">The next window lists what the page has. Nothing is created until you confirm.</p>',
      back + gap + button("Create equipment and review page", "ups-create", "primary", "", el.busy || !u.name.trim()));
  }
  const p = u.preview;
  if (stage(d) === "install" && (u.added || (p && !p.changes))) {
    return box(title +
      '<ol class="help"><li>Open ESPHome and press Install on this device.</li><li>Connect the UPS to the ESP32 with the USB cable.</li><li>If Home Assistant discovers a new ESPHome device, accept it.</li><li>Return here and press Refresh. The device will say Connected.</li></ol>' +
      '<p class="small-print">Ethernet board: power it with PoE or 5 V, and never connect a computer by USB at the same time as PoE.</p>',
      back + gap + button("Refresh", "ups-refresh", "primary", "", el.busy));
  }
  const snippet = p?.snippet ? `<p class="small-print">${p.existing_packages ? "Paste these lines inside the existing packages section, preserving its other entries." : "Paste this packages block into your device YAML in ESPHome."}</p><textarea class="code" readonly rows="${p.snippet.trim().split("\n").length + 1}" aria-label="YAML packages">${esc(p.snippet)}</textarea>` : "";
  const networkNote = p?.remove_sections?.length ? '<div class="info warn"><span>To switch to Ethernet, manually remove these Wi-Fi sections in ESPHome:</span> ' + p.remove_sections.map(x => `<code>${esc(x)}:</code>`).join(" ") + '</div>' : "";
  return box(title + '<p class="sub">2 · Prepare the shared packages. The Builder never edits your device YAML.</p>' +
    (stage(d) === "code" && !u.added ? field("Network", select("ups:network", u.network, NETWORKS.filter(([v]) => v !== "keep" || d.network))) : "") +
    (p ? snippet + networkNote +
      (u.added ? '<div class="info">Shared packages are ready. Edit and save your device YAML manually in ESPHome, then press Refresh.</div>' : "") +
      (!u.added && p.shared.length ? '<p class="small-print"><span>Shared files to write:</span> ' + p.shared.map(s => `<code>${esc(s.file)}</code>`).join(" ") + '</p>' : "") +
      (!u.added && p.others.length ? '<div class="info warn"><span>The shared firmware changes. These UPS use it too, after their next install:</span> ' + esc(p.others.join(", ")) + '</div>' : "") +
      '<p class="small-print">It includes the UPS settings with the guarded steps: select, stage, arm 30 s, apply and verify.</p>' : ""),
    back + gap + (u.added ? button("Refresh", "ups-refresh", "primary", "", el.busy) : button("Prepare shared packages", "ups-apply", "primary", "", el.busy || !p)));
}

/** What the generated UPS page has, in place of the drawing preview of other equipment. */
export function pageNote(page, h) {
  if (page.kind === "apc") {
    return '<ul class="list-clean"><li>Live diagram: utility, battery, transfer and load</li><li>Measurements; each value opens its history</li><li>24 h trends and event log</li></ul>' +
      (page.settings ? '<div class="info warn">UPS settings on this page write directly to the UPS.</div>' : page.allowed ? '<p class="sub">Home Assistant has no writable settings for this UPS. They are shown read-only.</p>' : READ_ONLY) +
      '<p class="small-print">Existing dashboards will not be overwritten.</p>';
  }
  return '<ul class="list-clean"><li>Live diagram: utility, battery, transfer and load</li><li>Measurements and power quality; each value opens its history</li><li>24 h trends and event log</li>' +
    (page.settings ? "<li>UPS settings: select, stage, arm 30 s, apply and verify</li>" : "") + "</ul>" +
    (page.settings ? "" : READ_ONLY) +
    '<p class="small-print">Existing dashboards will not be overwritten.</p>';
}
