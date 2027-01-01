# BMS Equipment Builder

**Connect. Visualize. Diagnose. Optimize.**

Open-source equipment engineering and operational intelligence for Home Assistant.

[Releases](https://github.com/controlauto/bms-equipment-builder/releases) · [Report an issue](https://github.com/controlauto/bms-equipment-builder/issues) · [Companion: BAS Wire Sheet](https://github.com/controlauto/bas-wiresheet)

### At a glance

| Engineering capability | What you can do |
| --- | --- |
| Equipment modeling | Start with 27 templates and map existing Home Assistant entities |
| Visualization | Generate animated P&ID views, isometric drawings of air handlers and heat exchangers and multi-equipment dashboards |
| Diagnostics | Review live and historical fault findings, point health and safety coverage |
| Commissioning | Capture live evidence, verify units and document equipment |
| Documentation | Export point schedules, sequences of operation and engineering reports |

Designed for HVAC professionals, controls engineers, system integrators and advanced Home Assistant users. Works with existing entities from BACnet, Modbus, MQTT, ESPHome and other integrations.

### The ControlAuto ecosystem

Use **BMS Equipment Builder** for equipment modeling, visualization and diagnostics, and [**BAS Wire Sheet**](https://github.com/controlauto/bas-wiresheet) for visual logic, simulation and TEMCO controller engineering. BAS Wire Sheet is optional; the Builder works independently.

**Get started:** see [Installation](#installation) and [Quick start](#quick-start). Install through Marketplace (HACS); use the custom-repository fallback until the catalog entry is available.

Turn the Home Assistant entities of a building automation system into engineered **equipment**: air handlers, heat exchangers, pumps, chillers, cooling towers, steam plants and VFDs. Map their points, review units and safeties, watch live diagnostics, and use the results everywhere in Home Assistant: devices, sensors, automations, dashboards and [BAS Wire Sheet](https://github.com/controlauto/bas-wiresheet). Version 1.26.1.

> **Read-only by design.** The Builder never commands equipment, writes setpoints or bypasses interlocks. It reads the entities you bind and writes only its own engineering records (and its own shared UPS packages under `/config/esphome/bms_builder/`; it never edits the user's device YAML, compiles or installs firmware). Independent safeties stay in your field devices and controllers. The only exception is opt-in: with *Operable controls in generated dashboards* on, generated pages place Home Assistant controls and BAS Wire Sheet output overrides, and the write is always made and checked by Home Assistant or BAS Wire Sheet, never by the Builder.

## Highlights

- **27 equipment templates** with standard point lists, sequences of operation, commissioning checklists and safety points.
- **Point mapping to existing entities** from any integration (BACnet, Modbus, MQTT, ESPHome, SNMP, templates…), with **smart suggestions** that recognise equipment by ID, name, controller reference or its monitoring list, point type and unit, and explain why.
- **Live and history diagnostics (FDD)**: short cycling, oscillating loops, frozen sensors, recurring findings, safety trips, impossible readings, command/proof and proof/current disagreements, heat exchanger capacity and overheat, reversed supply/return, both lead/lag pumps running, AHU mixed air outside OA/RA range, and your own reviewed alarm limits.
- **Native Home Assistant devices** for every equipment, with health, coverage and problem entities, plus **events** when a finding appears or clears.
- **APC Smart-UPS over BACnet**: map its points and create the same kind of operator page, with the live diagram, measurements, trends, settings and events of the UPS.
- **New UPS from an ESP32** (SolaHD SDU500 over USB): add an ESP32-S3 to ESPHome by Wi-Fi or Ethernet, choose it in the panel, prepare the shared packages, paste the displayed includes manually into your device YAML (merge into any existing `packages:` section), and press Install in ESPHome. When switching to Ethernet, manually remove the Wi-Fi sections indicated by the panel. The Builder then connects every point and creates the operator page. All units share one firmware file. UPS settings keep their guarded steps (select, stage, arm 30 s, apply, verify). The page needs button-card, card-mod, layout-card and apexcharts-card; without them the standard page is generated.
- **Engineering hygiene**: unit verification against live entities, safety coverage, duplicate binding detection, point health (offline / stale), revision history with restore, activity trail, quarantine of damaged records with a Repairs warning, inventory backup and restore, points schedule CSV, diagnostics download.
- **Reports and exports**: printable equipment report, equipment JSON, point map, sequence of operation, commissioning checklist, disabled alarm/trend plans, read-only YAML package, dashboard and SVG schematic. Native read-only dashboards can be created from the panel.
- **BAS Wire Sheet** (optional): isolated simulation of control blocks and template test benches, saved as monitoring-only drafts.

## Installation

1. In Home Assistant, open **Marketplace** (HACS), search for **BMS Equipment Builder**, and download the integration.
   - If the repository has not appeared in the default catalog yet, open ⋮ → *Custom repositories*, add `https://github.com/controlauto/bms-equipment-builder` as an **Integration**, and download it.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → BMS Equipment Builder.**
4. Open **BMS Equipment Builder** in the sidebar (administrators only).

Requires Home Assistant 2026.12 or later. BAS Wire Sheet is optional and only needed for the Logic Lab and test benches.

## Quick start

![Panel: the equipment tree and what is left to do](docs/images/panel-overview.png)

1. Press **+ New**, choose the type of equipment and give it a name.
2. In **Points**, press *Connect sure matches*, then choose a row and pick where the rest of the values come from. Mark points the equipment does not have. If a controller names its entities differently from the equipment (the equipment is `RTU-7` and its entities say `CV7`), put that name in **Details → Controller reference** first.
3. Confirm that each value and its unit are correct, and press **Save**.
4. In **Dashboard & files**, press *See and create dashboard*.
5. During commissioning, *Use live values* in **Checks** records a timestamped snapshot of the connected points as evidence; set the result and save.

The first page of each equipment lists what is left to do; *Continue* takes you to the next step. The dot next to each name in the tree is its worst status: problem, warning, points missing or ready.

![Points: live values, state and entity picker](docs/images/panel-points.png)

| Key | Action |
| --- | --- |
| `/` | Find equipment, a point or an entity |
| `Ctrl+S` | Save |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `↑` `↓` | Move in a list |
| `Esc` | Close |

## In Home Assistant

Every active equipment becomes a **device** (manufacturer *BMS Equipment Builder*, model = template) with:

| Entity | Type | Meaning |
|---|---|---|
| Health | sensor (enum) | `ok`, `info`, `warning` or `critical` — the worst live finding. Attributes list the findings and point health. |
| Problem | binary sensor (problem) | On while any warning or critical finding is active. |
| Findings | sensor | Number of active findings. |
| Mapping coverage | sensor (%) | Mapped template points; attributes give mapped, total and units verified. |
| Safety coverage | sensor (%) | Mapped independent safety statuses; attributes list the missing ones. |

Entities update when a bound point changes (debounced) and every minute. Archiving or deleting equipment removes its device.

### Events

- `bms_equipment_builder_finding` — `equipment_id`, `equipment_name`, `rule`, `severity`, `title`, `detail`, `points`
- `bms_equipment_builder_finding_cleared` — `equipment_id`, `rule`, `title`

Example automation: notify on critical findings.

```yaml
triggers:
  - trigger: event
    event_type: bms_equipment_builder_finding
    event_data:
      severity: critical
actions:
  - action: notify.notify
    data:
      title: "{{ trigger.event.data.equipment_name }}: {{ trigger.event.data.title }}"
      message: "{{ trigger.event.data.detail }}"
```

### P&ID views and system dashboards

**Create dashboard** on an equipment builds one page for the machine, in the order operators read it: navigation, a status banner (alarm pill, mode chips, key values), the animated P&ID, **Operator controls**, **Process & pumps**, **24-hour trends**, **Engineering adjustments** (grouped as supply setpoint, valve control, pump rotation, enable and limits, sensor diagnostics, transducers), the outdoor reset curve when the machine has one, **Alarms** (active conditions, 72 h history, reset) and **Configuration**. Every template has its own drawing, and the drawing follows the template's points; unmapped points are hidden.

Editable fields carry their group's colour; monitored values stay neutral. Nothing is editable unless the option *Operable controls in generated dashboards* is on and the machine is not listed as locked; limits, trips, alarm thresholds, interlocks and safeties are always read only.

The option *Dashboard style* chooses how the page is drawn. **native** uses core Home Assistant cards and the integration's own drawing cards. **enhanced** draws the same page with [button-card](https://github.com/custom-cards/button-card) and [card-mod](https://github.com/thomasloven/lovelace-card-mod) (pill navigation, banner with KPI tiles, +/- boxes, accent-coloured groups, a Grafana button that opens the machine's dashboard through ingress). **auto** (default) picks enhanced when both cards are installed.

If another dashboard already shows the equipment with a local drawing (`/local/...` floorplan card), the Builder reuses that drawing. A value is placed only where that view binds an element to exactly the point's entity. Elements shared by several entities are shown for review in the preview, and you decide whether to place them. The dashboard links back to the original view.

Select two or more equipment in **Equipment Manager → System view** to build one dashboard with an overview and a tab per equipment. You choose the order, and you confirm each connection port to port (for example *HX secondary supply → AHU heating coil supply*). Nothing is ever inferred from names or from being selected together. Without confirmed connections, the equipment is shown grouped.

### Isometric drawing of air handling units and heat exchangers

![Isometric drawing of an air handling unit](docs/images/isometric-ahu.png)

![Isometric drawing of a dual deck unit](docs/images/isometric-dual-deck.png)

![Isometric drawing of a heat exchanger](docs/images/isometric-hx.png)

Pages of air handling units and heat exchangers hold two drawings, the P&ID and an isometric cutaway, with a selector on top. Both come from the same mapped points; the rest of the page does not change. Other equipment shows its P&ID.

- The drawing follows the machine: a coil, a damper, a return fan, an exhaust damper or a pump is drawn only when its point is mapped.
- A unit whose valves are named *hot deck* and *cold deck* gets the dual deck drawing. Its preheat valve, hot deck temperature and minimum outdoor air damper are added when entities with the same name pattern exist.
- A heat exchanger shows one or two pumps, one or two valves, and steam with its condensate trap or a water primary. Water moves only with a pump proof, and the primary side only with an open valve.
- Each browser remembers the drawing it chose for each machine. Add `?pid=isometric` or `?pid=pid` to the address to fix one, for example on a wall display.
- The option *Machine drawing* offers both (default), the P&ID only or the isometric only.
- Air and the fan wheel move only with the run proof on. A missing value is a dash, an output that is not in Auto is amber, and each active alarm is named. The drawing never writes anything.
- The heating coil is drawn after the mixing box. Map *Air temperature after preheat coil* and both drawings place it in the outdoor air stream.
- A mapped point with no place on the drawing is listed under it.

The drawing cards are part of the integration and load with it, so there is no dashboard resource to add. Dashboards created with an earlier version keep their P&ID until you create them again.

### Output overrides on the P&ID (BAS Wire Sheet 0.13.0+)

When BAS Wire Sheet manages a controller's outputs (option *Outputs with Auto/Manual in Home Assistant*), a generated page lets operators **press and hold an output's symbol on the P&ID for 3 seconds** to put it in Auto, Manual ON / OFF or Manual at a value. A ring fills while holding; releasing earlier does nothing; the choice must be confirmed. A symbol shows **MAN**, **HAND** or **OFF** while its output is not in Auto. BAS Wire Sheet performs the write and its checks: an editor in person, full access, the output listed, safety and commissioning locks, read-back and history.

The hold is placed only when *Operable controls in generated dashboards* is on and the machine is not locked, and only on drawing rules that show exactly the output's entities:

- **same entity**: the drawing shows the output's own entity (the sensor's `point_entity_id`); placed automatically;
- **confirmed**: the drawing shows the output through another entity (a template, MQTT or Node-RED copy). Link it once in the equipment record (`output_overrides`: `[{mode_entity, entities, elements?}]`, through *patch*); `elements` optionally names the symbols, so pipes drawn from the same signal stay indicators. The dashboard preview lists the controller's outputs as candidates (same Home Assistant device as the machine's bound entities); nothing is inferred from names.

A rule receives the hold only when it shows exactly the linked entities: ducts, banners and other rules that combine other signals never do.

### BAS Wire Sheet, dashboards and Node-RED

The device entities are ordinary Home Assistant entities, so they can be used as inputs in BAS Wire Sheet sheets, Lovelace cards, Node-RED flows, template sensors and statistics like any other entity.

With BAS Wire Sheet installed, **BAS sheet** on an equipment builds a monitoring sheet from its bound points: Entity Input → Status Display per point, Data Freshness on analog readings and a critical Alarm on independent safety statuses. BAS Wire Sheet validates it and stores it as a draft named `mon_<equipment id>`; you review and start it there. The sheet only reads, checks and displays.

To keep an output without the hold, add `{"mode_entity": "sensor.<controller>_outN_mode", "off": true, "reason": "..."}` to `output_overrides`. Do this when Home Assistant itself writes that output: the controller's Manual would not hold against it.

## Diagnostic rules

| Rule | Severity | When |
|---|---|---|
| Safety status active | critical | A bound independent safety point reports a trip. |
| Implausible reading | warning | Outside the physical range for the unit (for example -40 °F from an open sensor). Mutes process rules for that equipment. |
| Reviewed limit | warning | Above/below a limit you entered in Review & Export. |
| Command without proof / proof without command | warning | Disagreement persisting over 2 minutes. |
| Proof without current / current without proof | warning | Run proof and motor current disagree. |
| HX not reaching setpoint | warning | Supply > 10 °F below setpoint at ≥ 95 % valve after 20 minutes of proven flow. |
| HX overheat | warning | Supply > 15 °F above setpoint with the valve open and flow proven. |
| Return warmer than supply | warning | Return > supply + 5 °F with flow proven (swapped or mislocated sensors). |
| Both pumps running | info | Lead and lag proven on for over 10 minutes. |
| Mixed air out of range | warning | MAT outside OAT…RAT ± 5 °F after 10 minutes of airflow. |
| Short cycling | warning | 6 or more starts of a pump, fan, drive, chiller or boiler in the last hour (recorder history). |
| Loop oscillation | warning | 6 or more reversals of at least 5 % on a valve, damper or speed command in 30 minutes (recorder history). |
| Frozen sensor | info | A feedback temperature unchanged for 12 hours. |
| Recurring finding | info | The same finding appeared 3 or more times in 24 hours. |

History rules run every 15 minutes and stay quiet when the recorder is not loaded or does not keep the entity.

The times, counts and bands above are the defaults. Change them under **Settings → Devices & services → BMS Equipment Builder → Configure**; the new thresholds apply immediately and are also used for stale points and for the freshness checks of BAS monitoring sheets.

## Languages

The panel and the Home Assistant entities are available in **English** and **Spanish**. The panel, the equipment report and the points schedule CSV follow your Home Assistant user language (Profile → Language). Equipment names, entity IDs and values are never translated. To add a language, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Data, privacy and safety

- Records, activity and revision history are stored in Home Assistant's `.storage` (`bms_equipment_builder.*`). Back them up with Home Assistant backups or *Download inventory backup*.
- *Download diagnostics* contains counts, rules and quarantine reasons only — no names, locations, notes, bindings or user names — so it is safe to attach to an issue. Never attach inventory backups or exports: they contain site data.
- Findings are engineering review aids, not a life-safety or alarm system.

## WebSocket API

All commands require an administrator. Main ones: `list`, `save`, `patch` (partial, revision-checked), `verify_units`, `delete`, `duplicate`, `history`, `restore_revision`, `backup`, `import_many` (with `dry_run`), `suggest`, `suggest_all`, `points_schedule`, `activity`, `export`, `validate`, `report`, `monitoring_sheet`, `dashboard_preview`, `systems`, `system_save`, `system_delete`, `system_preview`, `info`, `points_status`, `capture_evidence`, `dashboard_plan`, `diagnostics`. `info` lists which commands only read and which write, for MCP bridges and other clients that confirm writes. Prefix each with `bms_equipment_builder/`.

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Equipment templates and diagnostic rules from other sites are especially valuable.

## License

[MIT](LICENSE)
