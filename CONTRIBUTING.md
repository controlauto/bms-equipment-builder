# Contributing

Thanks for helping make BMS Equipment Builder useful for more buildings.

## Ground rules

- **Guarded writes only.** All writes go through `control.py`: administrators only, entities of the equipment only, never safety, interlock or protection entities, never locked equipment, value checks and an audit entry for every write. Never add a path that writes around it or bypasses interlocks. Exports and test benches stay reference-only (`tests/test_safety.py`).
- **No site data.** Do not commit real equipment records, entity IDs, IP addresses, hostnames, building names or exports. Use generic examples (`hx_9`, `sensor.unit_1_swt`).
- **Records stay compatible.** Inventory records keep schema version 1. Add new data in separate stores so older releases can still load the inventory.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install ruff pytest-homeassistant-custom-component
ruff check . && ruff format --check .
pytest -q
node --check custom_components/bms_equipment_builder/frontend/builder.js
```

CI runs the same checks plus Home Assistant's `hassfest` and the HACS validation.

## Good first contributions

- **Diagnostic rules** in `insights.py`: each rule reads only bound points, must stay quiet when data is missing, and needs a test with a realistic scenario.
- **Templates and aliases**: new equipment variants in `catalog.py`, and naming aliases in `wizard.py` so suggestions recognise more BMS conventions.
- **Translations**: entity names and states live in `translations/<lang>.json`; the panel uses
  `frontend/i18n.js` (an exact-text dictionary plus patterns for dynamic messages). Add your
  language there and to `detectLanguage`.

## Pull requests

Describe the behaviour change, add or update tests, and update `CHANGELOG.md` under the next version.
