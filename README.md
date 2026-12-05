# BMS Equipment Builder

Turn the Home Assistant entities of a building automation system into engineered **equipment**: air handlers, heat exchangers, pumps, chillers, cooling towers, steam plants and VFDs. Map their points, review units and safeties, watch live diagnostics, and use the results everywhere in Home Assistant: devices, sensors, automations, dashboards and [BAS Wire Sheet](https://github.com/controlauto/bas-wiresheet). Version 1.6.0.

> **Read-only by design.** The Builder never commands equipment, writes setpoints or bypasses interlocks. It reads the entities you bind and writes only its own engineering records. Independent safeties stay in your field devices and controllers.

## Highlights

- **26 equipment templates** with standard point lists, sequences of operation, commissioning checklists and safety points.
- **Point mapping to existing entities** from any integration (BACnet, Modbus, MQTT, ESPHome, SNMP, templates…), with **smart suggestions** that recognise equipment by ID, name or controller reference, point type and unit, and explain why.
- **Live diagnostics (FDD)**: safety trips, impossible readings, command/proof and proof/current disagreements, heat exchanger capacity and overheat, reversed supply/return, both lead/lag pumps running, AHU mixed air outside OA/RA range, and your own reviewed alarm limits.
- **Native Home Assistant devices** for every equipment, with health, coverage and problem entities, plus **events** when a finding appears or clears.
- **Engineering hygiene**: unit verification against live entities, safety coverage, duplicate binding detection, point health (offline / stale), revision history with restore, activity trail, quarantine of damaged records with a Repairs warning, inventory backup and restore, points schedule CSV, diagnostics download.
- **Exports**: equipment JSON, point map, sequence of operation, commissioning checklist, disabled alarm/trend plans, read-only YAML package, dashboard and SVG schematic. Native read-only dashboards can be created from the panel.
- **BAS Wire Sheet** (optional): isolated simulation of control blocks and template test benches, saved as monitoring-only drafts.

## Installation

1. In Home Assistant, open **Marketplace** (HACS) → ⋮ → *Custom repositories*, add `https://github.com/controlauto/bms-equipment-builder` as an **Integration**, and download it.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → BMS Equipment Builder.**
4. Open **BMS Equipment Builder** in the sidebar (administrators only).

Requires Home Assistant 2026.12 or later. BAS Wire Sheet is optional and only needed for the Logic Lab and test benches.

## Quick start

1. **New equipment** → choose a template → enter ID and name. If a controller names its entities differently from the equipment (for example the equipment is `RTU-7` and its controller entities say `CV7`), put that name in *Controller reference*.
2. **Map points**: use *Suggest*, review each candidate and its reasons, then save. *Smart suggestions* in the header scans the whole inventory.
3. **Review & Export**: *Mark N matching units as verified* checks units against the live entities; *Validate mapping* lists review items and live diagnostics.
4. Watch the equipment list: badges show offline/stale points, findings and safety coverage. *Diagnostics* opens the details.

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

### BAS Wire Sheet, dashboards and Node-RED

The device entities are ordinary Home Assistant entities, so they can be used as inputs in BAS Wire Sheet sheets, Lovelace cards, Node-RED flows, template sensors and statistics like any other entity.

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

## Data, privacy and safety

- Records, activity and revision history are stored in Home Assistant's `.storage` (`bms_equipment_builder.*`). Back them up with Home Assistant backups or *Download inventory backup*.
- *Download diagnostics* contains counts, rules and quarantine reasons only — no names, locations, notes, bindings or user names — so it is safe to attach to an issue. Never attach inventory backups or exports: they contain site data.
- Findings are engineering review aids, not a life-safety or alarm system.

## WebSocket API

All commands require an administrator. Main ones: `list`, `save`, `patch` (partial, revision-checked), `verify_units`, `delete`, `duplicate`, `history`, `restore_revision`, `backup`, `import_many` (with `dry_run`), `suggest`, `suggest_all`, `points_schedule`, `activity`, `export`, `validate`. Prefix each with `bms_equipment_builder/`.

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Equipment templates and diagnostic rules from other sites are especially valuable.

## License

[MIT](LICENSE)

## Process and system dashboards

Save an equipment record and choose **Create native dashboard** to preview its process view.
Map the existing dashboard URL to retain direct access to the original operator graphic.
**Original view** opens that local operator screen directly. If its configuration contains
a floorplan card using a local SVG, the preview also includes the original artwork as a
static reference. Site actions, functions, bindings and stylesheets are not imported.
The generated live diagram shows the template's monitoring points and the actual states of assigned entities.
Unmapped points are marked explicitly. Equipment details include the full point schedule.

In Equipment Manager, use **Select for system** on two or more active records, then
**Preview system P&ID**. The combined overview follows selection order. Each unit also has
its own detail tab. Confirm creation after reviewing the preview. Equipment selection alone
does not establish piping connections. Existing dashboard paths are protected against overwrite.
