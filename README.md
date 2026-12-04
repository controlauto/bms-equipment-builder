# BMS Equipment Builder

An admin-only Home Assistant integration for building automation engineering. Version 1.1.0.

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

## Support

Open an issue with a sanitized reproduction. Never attach credentials or production configuration.
