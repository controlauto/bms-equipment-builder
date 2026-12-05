# Changelog

## 1.6.1

- Preview a native monitoring diagram for any equipment template, with mapped states,
  explicit unmapped readings and reviewed Recorder trends.
- Select multiple active records in Equipment Manager to create a combined system overview
  with an equipment tab per record. Original dashboard links open the existing site views.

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
