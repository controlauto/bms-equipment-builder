"""APC Smart-UPS read over BACnet: the operator page of a UPS with a network management card.

The Home Assistant device gives the UPS objects by the names its card publishes, so a renamed
entity still works. A setting is shown as a control only when Home Assistant has a writable
entity for it and controls are on; otherwise the same row shows the value and nothing else.
"""

from __future__ import annotations

import json
import re

from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

from .catalog import ROOT

TEMPLATE_ID = "ups_apc_smt"

# point tag -> object name published by the card
POINTS = {
    "INPUT_V": "sensor.utility_voltage_1",
    "INPUT_HZ": "sensor.utility_input_frequency",
    "OUTPUT_V": "sensor.output_voltage_1",
    "OUTPUT_HZ": "sensor.output_frequency",
    "OUTPUT_A": "sensor.output_load_current_1",
    "LOAD_W_PCT": "sensor.output_watts_phase_1",
    "LOAD_VA_PCT": "sensor.output_va_phase_1",
    "BATT_CHARGE": "sensor.battery_state_of_charge",
    "BATT_V": "sensor.positive_battery_voltage",
    "BATT_TEMP": "sensor.battery_temperature",
    "RUNTIME_LEFT": "sensor.runtime_remaining",
    "COMM_LOSS": "binary_sensor.lostupscomm",
    "ON_BATTERY": "binary_sensor.onbattery",
    "LOW_BATTERY": "binary_sensor.lowbattery",
    "BATT_REPLACE": "binary_sensor.badbattery",
    "BATT_DISCONNECTED": "binary_sensor.batterydisconnected",
    "CHARGER_FAULT": "binary_sensor.batterychargerinoperable",
    "OVERLOAD": "binary_sensor.overload",
    "SELF_TEST_FAILED": "binary_sensor.selftestfailed",
    "UPS_ALARM": "binary_sensor.alarm",
}
CONTROL_DOMAINS = ("number", "select", "switch")
VALUE_DOMAINS = ("sensor", "binary_sensor")
ENTITY = re.compile(r"\b(?:sensor|binary_sensor|number|select|switch)\.[a-z0-9_]+")


def objects_of(hass, record):
    """{'sensor.utility_voltage_1': entity_id} of the UPS this equipment is connected to.

    The device is the one most of the bound points belong to."""
    registry = er.async_get(hass)
    count = {}
    for binding in record.get("bindings", {}).values():
        entity = registry.async_get(binding.get("entity_id") or "")
        if entity and entity.platform == "bacnet" and entity.device_id:
            count[entity.device_id] = count.get(entity.device_id, 0) + 1
    if not count:
        return {}
    out = {}
    for e in er.async_entries_for_device(registry, max(count, key=count.get)):
        if e.platform == "bacnet" and e.original_name:
            out.setdefault(f"{e.domain}.{slugify(e.original_name)}", e.entity_id)
    return out


def load_page():
    return json.loads((ROOT / "ups_apc_page.json").read_text(encoding="utf-8"))


def _row(item, objects, writable, text_row):
    """One line of the settings cards, or None when this UPS does not have it."""
    key, name = item["setting"], item["name"]
    control = next(
        (objects[f"{d}.{key}"] for d in CONTROL_DOMAINS if f"{d}.{key}" in objects), None
    )
    value = next((objects[f"{d}.{key}"] for d in VALUE_DOMAINS if f"{d}.{key}" in objects), None)
    if control and writable:
        return {"entity": control, "name": name}
    if value and not item.get("text"):
        return {"entity": value, "name": name}
    if value or control:
        row = {**text_row, "entity": value or control, "name": name}
        if item.get("icon"):
            row["icon"] = item["icon"]
        if not value:
            # More info of a number, list or switch could change the UPS.
            row["tap_action"] = {"action": "none"}
        return row
    return None


def _settings(cards, objects, writable, text_row):
    """Fill the settings cards. Returns the cards and whether any of them can change the UPS."""
    out, controls = [], False
    for card in cards:
        groups = []
        for group in card.get("cards", []):
            if any("setting" in row for row in group.get("entities", []) if isinstance(row, dict)):
                rows = [
                    _row(r, objects, writable, text_row) if "setting" in r else r
                    for r in group["entities"]
                ]
                rows = [r for r in rows if r]
                if not any("entity" in r for r in rows):
                    continue
                controls |= any(
                    r.get("entity", "").split(".")[0] in CONTROL_DOMAINS and "type" not in r
                    for r in rows
                )
                group = {**group, "entities": rows}
            groups.append(group)
        out.append({**card, "cards": groups})
    return out, controls


def _refresh(node, ids):
    """Cards marked "own" are drawn again only when an entity they show changes, not on every
    change in Home Assistant."""
    if isinstance(node, list):
        return [_refresh(x, ids) for x in node]
    if not isinstance(node, dict):
        return node
    node = {k: _refresh(v, ids) for k, v in node.items()}
    if node.get("triggers_update") == "own":
        node["triggers_update"] = sorted(ids & set(ENTITY.findall(json.dumps(node))))
    return node


def page_view(record, objects, writable, page, temp_unit="°F"):
    """(view, has controls) of the UPS, or None when it lacks objects the page needs."""
    from .ups import TOKEN, _plain

    names = set(TOKEN.findall(json.dumps(page["cards"], ensure_ascii=False)))
    if [n for n in names if n not in objects]:
        return None
    cards, controls = _settings(page["cards"], objects, writable, page["text_row"])
    if not controls:
        cards = [c for c in cards if c["cards"][:1] and c["cards"][0].get("type") != "markdown"]
    table = {
        f"{d}.{k}": objects[f"{d}.{k}"]
        for k in page["keys"]
        for d in ("sensor", "binary_sensor", "number", "select")
        if f"{d}.{k}" in objects
    }
    flags = sorted(
        e
        for n, e in objects.items()
        if n.startswith("binary_sensor.") and "externalswitch" not in n
    )
    name, place = _plain(record["name"]), _plain(record.get("location"))
    load = re.sub(r"^\s*UPS[\s:_-]*", "", name, flags=re.I) or name
    values = {
        "MAP": json.dumps(table, separators=(",", ":")),
        "FLAGS": json.dumps(flags, separators=(",", ":")),
        "NAME": name,
        "MODEL": _plain((record.get("controller") or {}).get("model")) or "APC Smart-UPS",
        "PLACE": place + " · " if place else "",
        "LOAD": load if len(load) <= 24 else load[:23].rstrip() + "…",
        "LOADSIZE": "15" if len(load) <= 16 else "11.5",
        "TEMP_UNIT": temp_unit,
        "SETTINGS": "Engineering adjustments" if controls else "Engineering diagnostics",
        "SETTINGS_NOTE": "UPS transfer points, battery and outlet settings"
        if controls
        else "Read-only values from the UPS",
    }
    text = json.dumps(cards, ensure_ascii=False)
    text = re.sub(
        r"@([A-Z_]+)@",
        lambda m: json.dumps(values[m.group(1)], ensure_ascii=False)[1:-1],
        text,
    )
    text = TOKEN.sub(lambda m: objects[m.group(1)], text)
    view = {
        "title": record["name"],
        "path": "overview",
        "type": "panel",
        "icon": "mdi:power-plug-battery",
        "background": "#0a1017",
        "cards": [
            {"type": "vertical-stack", "cards": _refresh(json.loads(text), set(objects.values()))}
        ],
    }
    return view, controls
