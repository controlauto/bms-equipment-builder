# Changelog

## 1.11.0

- **Operate mode.** An administrator can now write the commands, setpoints and settings of an equipment: start/stop and enables, setpoints, valve manual mode and position, and tuning (gains, rates, delays, bands).
  - **Panel:** *Operate* on each equipment lists the writable entities with their current value and limits. Every write shows the current and the new value and waits for confirmation.
  - **P&ID dashboards:** binary commands are underlined. Tapping one asks "*label*: on → off?" and writes through the guarded `bms_equipment_builder.write` service. Other writable values open the Operate dialog.
- **Guardrails that cannot be switched off from the panel:**
  - Only administrators, and only entities that belong to the equipment.
  - These are never writable:
    - safety points;
    - interlocks, trips and alarm or protection limits;
    - the thresholds that declare a fault (proof current and delay, minimum-OK pressure);
    - sensor calibration and scaling;
    - alarm setpoints written as low/high setpoints;
    - equipment listed under **Locked equipment** in the integration options.
  - Values are checked against the entity's own limits and options. Each write is one Home Assistant service call with the operator's context, recorded in the activity trail with the value before and after.
- **Edit entities everywhere.** *Edit entity* renames an entity ID (and its name). The preview lists every place that mentions the ID. Applying it updates the Home Assistant entity (recorder history moves with it), Builder records, storage dashboards and YAML (configuration, automations, scripts, scenes, packages, YAML dashboards).
  - Each YAML file is backed up first as `*.bms-<time>.bak`.
  - Automations, scripts, scenes and templates are reloaded.
  - Only the exact ID is replaced. Node-RED flows and other integrations' storage are listed for manual update.
- New: WebSocket `operate_points`, `write`, `entity_preview`, `entity_apply`; service `bms_equipment_builder.write`; option `locked_equipment`.

## 1.10.1

- **Detailed equipment artwork** in generated P&IDs:
  - pumps: end-suction pump on a baseplate with volute, impeller window, bolted flanges, bearing frame, coupling guard and TEFC motor with fins, terminal box and fan cover;
  - fans: centrifugal fan with scroll housing, wheel, belt drive and spring isolators; cooling towers get an axial fan stack;
  - heat exchangers: shell-and-tube with channel heads, girth flanges, saddles, nozzles and a cut-away of tubes and baffles.
- Pump branches show an isolation valve on the suction and a check valve on the discharge. Steam enters the top shell nozzle through the control valve, and condensate leaves the bottom nozzle through the trap.
- **Run and fault looks**: while a mapped run proof is on, the pump or fan is redrawn in green; while a mapped fault is on, in red. This uses a native conditional image, so a command alone never turns a symbol green.
- Subtle drawing grid, as in hand-made BMS drawings.

## 1.10.0

- **P&ID view per equipment** for all 26 templates. The drawing follows the template's own
  points: a cooling-only AHU shows only its cooling coil, a water-to-water heat exchanger two
  water circuits, a duplex station two pumps in parallel, a steam heat exchanger its control
  valve on the steam line and a trap on the condensate. Each value sits next to its symbol;
  points without a symbol go to an "Other points" strip. Trends are under the drawing, then the
  point list.
- Live values are Home Assistant state labels, so **Unmapped** (drawn), **Unavailable** and a
  valid **0** stay distinct. Valve command and measured position are separate values. A pump or
  fan is marked running only from a mapped run proof, never from its command.
- **Reuses an existing drawing** when another view already shows the equipment with a local SVG
  (`/local/...`, floorplan card). A value is placed only where that view binds a drawing element
  to exactly the point's entity. Elements shared by several entities are offered for review in
  the preview and placed only when the administrator ticks them. Everything else is listed
  under the drawing. The dashboard links to the original view. The drawing is sanitised (no
  scripts, event handlers, external references or imports) and stays inside Home Assistant.
- **System views**: select two or more saved equipment in Equipment Manager, order them, preview
  the composition and create one dashboard with an overview tab and one tab per equipment. It
  works with equipment of the same template or of different families.
  - Connections are drawn only when the administrator picks both ports and confirms the link;
    until then the equipment is shown grouped.
  - Ports carry a medium (water, hot water, chilled water, condenser water, steam, condensate,
    air, signal); an outlet must join an inlet of the same medium.
  - Systems are kept in their own store (`bms_equipment_builder.systems`); equipment records
    and their revisions are unchanged.
- Generated dashboards stay monitoring only: native cards, no service calls, toggles, setpoint
  writes or JavaScript. Taps open more-info only for sensors and binary sensors. New dashboards
  only, after explicit confirmation; existing dashboards are never overwritten.
- New WebSocket commands: `systems`, `system_save`, `system_delete`, `system_preview`;
  `dashboard_preview` returns the P&ID review and accepts `accepted` and `generic`.

## 1.9.0

- **Adjustable diagnostic thresholds** (Settings → Devices & services → BMS Equipment Builder →
  Configure): stale after, frozen temperature, settle time, heat exchanger warm-up, short-cycling
  starts, oscillation reversals/window/swing, and the HX capacity and overheat bands. Changes apply
  at once (history rules included) without a restart; defaults are the previous fixed values.
  Finding texts state the configured times. The current thresholds appear in *Download
  diagnostics*.
- **Report and points schedule in your language**: the HTML report and the CSV follow the Home
  Assistant user language (English or Spanish), including findings, point labels, roles, statuses
  and activity. Equipment names, entity IDs, values and units are never translated.
- **BAS Wire Sheet monitoring sheet** per equipment (*BAS sheet* button): one row per bound point
  with Entity Input → Status Display, a Data Freshness check on analog readings (using the stale
  threshold) and a critical Alarm on independent safety statuses. It is validated by BAS Wire Sheet
  and saved as a draft (`mon_<equipment id>`, updated in place with a version check); it is not
  started. The sheet can only read, check and display: no block can write or command.
- Activity entries (created, updated, duplicated, reverted, units verified) are translated in the
  panel.

## 1.8.0

- Spanish as a second language for the whole panel: navigation, editor, review, diagnostics,
  suggestions, history, notices and modals, plus template names, point labels, sequences of
  operation, commissioning tests and logic blocks. Live diagnostic titles and review messages are
  translated with their point names. The language follows the Home Assistant user language
  (Spanish when it starts with `es`); English stays the default.
- Translations live in `frontend/i18n.js` and are applied to the rendered panel, so new languages
  can be added without touching the panel code.

## 1.7.0

- History-based diagnostics from the Home Assistant recorder (every 15 minutes; quiet without the
  recorder): **short cycling** (6+ starts of a pump, fan, drive, chiller or boiler in an hour) and
  **loop oscillation** (6+ reversals of at least 5 % on a valve, damper or speed command in 30
  minutes).
- **Frozen sensor** (info): a feedback temperature unchanged for 12 hours.
- **Recurring finding** (info): the same finding appeared 3+ times in 24 hours.
- **Equipment report**: one-click standalone HTML (health, diagnostics, coverage, points with live
  values and unit checks, commissioning checklist, sequence, recent changes), printable.
- **Live commissioning evidence**: *Capture live evidence* fills a checklist row with a timestamped
  snapshot of the equipment's bound points; the engineer still sets the result and saves.
- Suggestions also consider the entities listed in the equipment's monitoring, and may offer an
  outdoor-air sensor already shared by other equipment for OAT.

## 1.6.0

Community release: everything the Builder knows is now available across Home Assistant.

- Native devices: one Home Assistant device per active equipment with Health (ok/info/warning/
  critical), Problem, Findings, Mapping coverage and Safety coverage entities. They update when a
  bound point changes (debounced) and every minute; archived or deleted equipment is removed.
- Events `bms_equipment_builder_finding` and `bms_equipment_builder_finding_cleared` for
  automations, notifications and work-order integrations.
- The entities can be used directly in BAS Wire Sheet, dashboards, Node-RED and templates.
- Spanish translation; entity names and states are translated.
- Community: MIT license, generic README with examples, contributing guide, issue templates, and
  hassfest + HACS validation in CI.

## 1.5.2

- `patch` WebSocket command: partial, revision-checked update of one equipment (bindings per point,
  controller, location, notes, lifecycle). Fields not mentioned are kept.
- `verify_units` WebSocket command: marks `unit_verified` only where the live entity unit equals the
  template unit, decided by the server from live states; recorded in the activity trail.

## 1.5.1

Suggestion engine tuned on the first production run:

- Measured analog values are only suggested from `sensor` entities; `number` entities are
  writable settings.
- Commands are never suggested from settings such as manual, maximum, minimum or limit values.
- HA alarm-panel entities are not offered as independent safety devices, and other alarm signals
  for safety points are marked for review instead of confident.

## 1.5.0

- Live diagnostics (FDD): read-only engineering rules over each equipment's bound points, shown as
  badges in the list, a Diagnostics view per equipment and in Review & Export. Rules: safety status
  active (critical), physically implausible readings (for example -40 °F open sensors), reviewed
  alarm limits exceeded, command without run proof and proof without command (persisting over
  2 minutes), proof without motor current and current without proof, heat exchanger not reaching
  setpoint with the valve fully open after a 20-minute warm-up, supply well above setpoint with the
  valve open, return warmer than supply with flow, both lead/lag pumps running, and AHU mixed air
  outside the outdoor/return range with airflow. Process rules are muted while a sensor is faulty.
- Safety coverage: how many independent safety statuses each template expects and which are not
  mapped yet.
- Smarter suggestions: equipment is recognised by ID, name and controller reference in both the
  entity ID and the friendly name, variant suffixes such as HX75T are accepted, aliases cover
  common BMS naming, and each candidate explains its evidence. *Smart suggestions* scans the whole
  inventory at once; nothing is applied until the equipment is reviewed and saved.
- Diagnostics download adds finding counts by rule and safety coverage totals (no site details).

## 1.4.1

- Points schedule CSV: plain numbers such as `-40` are no longer prefixed with an apostrophe;
  formula-like text is still neutralised.

## 1.4.0

- Live point health: the equipment list shows how many mapped points are offline
  (`unavailable`/`unknown`) or stale (analog feedback without a report for over 1 hour; setpoints
  and commands are never marked stale). Details appear as review items.
- Unit check against the live entity: flags a unit different from the template (for example °C
  instead of °F) or an analog entity that reports no unit.
- One-click review aid: "Mark N matching units as verified" sets `unit_verified` only where the
  live unit equals the template unit; the change stays in the editor until it is saved.
- Duplicate binding detection: an entity bound twice in one equipment, or to another equipment's
  point, is flagged. One outdoor-air sensor shared as OAT by several units is expected and not
  flagged.
- Revision history: the last 10 saved revisions of each equipment are kept in a separate store
  (existing records get a baseline on first start). Any earlier revision can be restored as a new
  revision, and a deleted equipment can be re-created from its history.
- Points schedule: download every active equipment point with its binding, live value, units and
  review status as CSV (spreadsheet formulas are neutralised).

## 1.3.0

- Preserve invalid inventory entries in Store v1 and list them separately, with the reason, for
  administrator review.
- Reserve quarantined IDs and report duplicate destinations explicitly.
- Add confirmed, revision-checked deletion for archived and quarantined entries. A quarantined
  entry without a usable revision reports a null revision.
- Exclude the opposite coil valve family from heating-only and cooling-only AHUs.
- Report skipped simulation blocks and identify numeric parameters that require a value.
- Reload the catalog on entry setup and version the panel asset from the manifest.
- Keep native dashboard creation and saving validated simulation sheets as BAS Wire Sheet drafts,
  both after explicit confirmation and never overwriting existing items. Each can now also be
  downloaded as JSON for offline review.
- Raise a Repairs warning while any record is quarantined; it clears when the last one is deleted.
- Record an activity trail (created, updated, archived, restored, duplicated, imported, deleted,
  with user and revision) in a separate store, shown as Recent activity in the panel and logged at
  INFO. Inventory records keep the 1.2.0 shape, so a rollback still loads them.
- Download a full inventory backup from the panel. Importing that file restores only the records
  that are missing; existing records are never overwritten.
- Add Home Assistant diagnostics with counts, quarantine reasons and recent actions only (no names,
  locations, notes, bindings or user names).
- Add CI (ruff, panel syntax, JSON, version/changelog consistency, tests) and safety regression
  tests asserting that every template's exports, native dashboards and test benches stay free of
  services, automations, actions, writes and deployment.
