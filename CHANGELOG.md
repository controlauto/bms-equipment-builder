# Changelog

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
