# BMS Equipment Builder

An admin-only Home Assistant integration for building automation engineering. Version 1.5.2.

## Features

- 26 reusable equipment templates covering AHUs, heat exchangers, pump groups, chillers, cooling towers, steam systems, VFDs and alarms.
- Protocol metadata and point mapping to existing Home Assistant entities.
- Existing equipment inventory with read-only live states and links to existing dashboards.
- Revision-controlled local inventory, non-overwriting batch import, duplication, commissioning checklists, and portable engineering ZIP exports.
- Isolated simulations using the optional BAS Wire Sheet integration (native runtime tested against 0.12.1). No controller deployment.

## Installation

Add this GitHub repository to Home Assistant Marketplace as a custom integration repository, install, and follow the Marketplace's restart instructions if needed. Add **BMS Equipment Builder** under Settings → Devices & services → Add integration. Open its sidebar panel as an administrator.

Requires Home Assistant 2026.12.0 or later. BAS Wire Sheet is optional, required only for the Logic Lab.

## Existing equipment

Use the Equipment Manager to create a record, select an equipment template, and map existing entity IDs. The Monitor tab uses live Home Assistant states; it does not execute services. Existing dashboard paths are local links. A missing entity stays unavailable. Equipment records are engineering references, not proof of commissioning.

Administrators may validate an array of equipment records using the WebSocket command `bms_equipment_builder/import_many` with `dry_run: true` before saving with `dry_run: false`. Existing IDs are never overwritten. Keep site-specific files private.

Exports are review-only. No active control, credentials, scans, or field deployment are included. Review units, safety interlocks and local procedures independently before using any engineering export.

## Operations (1.3)

- **Quarantine.** A stored record that no longer validates (for example after a template change) is set aside unchanged instead of blocking the integration. Its reason appears in the panel and the log, and Settings → Repairs shows a warning until it is deleted or re-created.
- **Recent activity.** Every inventory change is recorded with time, user and revision (last 200 events) and shown under the equipment list.
- **Backup and restore.** *Download inventory backup* saves every record, plus quarantined entries for reference. Importing the backup file restores only records that are missing. Keep backups private: they contain site data.
- **Diagnostics.** Settings → Devices & services → BMS Equipment Builder → Download diagnostics gives counts, quarantine reasons and recent actions without names, locations, notes, bindings or user names.
- **Rollback to 1.2.0.** Inventory records keep the 1.2.0 format. Delete quarantined entries before downgrading: 1.2.0 cannot load a store that contains them.

## Live review (1.4)

- **Point health.** The equipment list tags equipment with offline (`unavailable`/`unknown`) or stale points. Stale means an analog feedback point has not reported for more than an hour; setpoints and commands are never marked stale.
- **Units.** Review items flag a live unit that differs from the template, or an analog entity without a unit. In Review & Export, *Mark N matching units as verified* marks only the points whose live unit matches; save the equipment to keep it.
- **Duplicate bindings.** An entity bound twice in the same equipment, or used by another equipment for a different purpose, is a review item. A shared outdoor-air sensor bound as OAT on several units is expected.
- **Revision history.** *History* on each row lists the last 10 saved revisions. *Restore* saves an earlier revision as a new one; the current revision stays in the history. A deleted equipment can be re-created the same way.
- **Points schedule.** *Points schedule (CSV)* downloads every point of every active equipment with binding, live value, units and review status.

## Live diagnostics (1.5)

- **Diagnostics.** Each equipment is checked against engineering rules using only its bound points: safety statuses active, impossible readings (for example -40 °F from an open sensor), your reviewed alarm limits, command/proof and proof/current disagreements, heat exchangers that cannot reach setpoint with the valve fully open after warm-up or overshoot with the valve open, reversed supply/return temperatures, both lead/lag pumps running, and AHU mixed air outside the outdoor/return range. Findings are review aids; nothing is commanded or alarmed.
- **Safety coverage.** Shows which independent safety statuses of the template are not mapped yet.
- **Smart suggestions.** Finds candidate entities for every equipment at once, matching the equipment ID, name or controller reference (set the controller reference when a controller uses its own name, for example CV406), point type and unit. Open an equipment to review and save.

## Automation API (1.5.2)

Administrators can make small, revision-checked changes over the WebSocket API without resending a whole record: `bms_equipment_builder/patch` (`equipment_id`, `expected_revision`, `changes` with `bindings`, `controller`, `location`, `notes` or `lifecycle`) and `bms_equipment_builder/verify_units` (`equipment_id`, `expected_revision`), which verifies only units that match the live entity.

## Support

Open an issue with a sanitized reproduction and the diagnostics file. Never attach credentials, production configuration or inventory backups.

## Version 1.2 — Equipment Creation Wizard

The wizard proposes existing HA entities matching the exact equipment identity, point type and engineering unit. Unique matches can be applied as a batch after review. Ambiguous matches remain selectable, and entities assigned to other inventory records are excluded. All suggested bindings remain unverified until reviewed.

In Review & Export, choose recorded analog trends and enter optional reviewed alarm ranges. Alarm ranges are inactive engineering references, not live alarm rules. After saving a record, create a new native read-only dashboard (markdown and Recorder history only, admin-only, never overwriting an existing dashboard) after confirming the preview, or download its configuration as JSON for review.

The SOO step offers a template BAS test bench. Enter explicit synthetic inputs for required ports. The generated native monitoring-only graph contains isolated block circuits, not a commissioned sequence. It must pass BAS Wire Sheet validation before it can be saved as a new monitoring-only BAS Wire Sheet draft or downloaded as JSON. It is never deployed, committed or connected to live entities.

Existing inventory records remain compatible. No configuration migration is required.
