"""1.9.0: BAS Wire Sheet monitoring sheet generated per equipment."""

import pytest

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.insights import resolve_limits
from custom_components.bms_equipment_builder.model import clean_record
from custom_components.bms_equipment_builder.wizard import MONITORING_BLOCKS, monitoring_sheet

CATALOG = load_catalog()


def hx(**bindings):
    return clean_record(
        {
            "id": "hx_9",
            "name": "HX-9",
            "template_id": "hx_leadlag",
            "bindings": {tag: {"entity_id": entity} for tag, entity in bindings.items()},
        },
        CATALOG,
    )


RECORD = hx(
    SWT="sensor.hx9_swt",
    WATER_SP="sensor.hx9_sp",
    VALVE_CMD="sensor.hx9_valve",
    PUMP_A_PROOF="binary_sensor.hx9_pump_a",
    HIGH_TEMP_TRIP="binary_sensor.hx9_high_temp",
    LEAD="sensor.hx9_lead",
)


def by_id(sheet):
    return {b["id"]: b for b in sheet["blocks"]}


def test_sheet_only_reads_checks_and_displays():
    sheet = monitoring_sheet(CATALOG, RECORD)
    assert sheet["schema"] == "bas-wiresheet/1"
    assert sheet["mode"] == "monitoring"
    assert sheet["id"] == "mon_hx_9"
    assert {b["type"] for b in sheet["blocks"]} <= MONITORING_BLOCKS
    assert all(b["params"].get("ha_publish", "Off") == "Off" for b in sheet["blocks"])
    ids = {b["id"] for b in sheet["blocks"]}
    for w in sheet["wires"]:
        assert w["from"]["block"] in ids and w["to"]["block"] in ids
    assert len({w["id"] for w in sheet["wires"]}) == len(sheet["wires"])


def test_inputs_units_ranges_and_freshness():
    blocks = by_id(monitoring_sheet(CATALOG, RECORD))
    swt = blocks["in_swt"]["params"]
    assert swt["entity_id"] == "sensor.hx9_swt"
    assert (swt["value_type"], swt["unit"], swt["equipment"]) == ("number", "°F", "hx_9")
    assert (swt["valid_min"], swt["valid_max"]) == (-30.0, 260.0)
    assert blocks["fresh_swt"]["params"]["stale_after_s"] == 3600
    # setpoints and commands are not readings: no freshness check
    assert "fresh_water_sp" not in blocks and "fresh_valve_cmd" not in blocks
    assert blocks["in_pump_a_proof"]["params"]["value_type"] == "boolean"
    assert "fresh_pump_a_proof" not in blocks


def test_safety_status_gets_a_critical_alarm_and_enumerated_points_are_skipped():
    sheet = monitoring_sheet(CATALOG, RECORD)
    blocks = by_id(sheet)
    alarm = blocks["alarm_high_temp_trip"]["params"]
    assert alarm["severity"] == "critical"
    assert "HX-9" in alarm["label"]
    assert sheet["skipped"] == ["LEAD"]
    assert not any(b["type"] == "alarm" for k, b in blocks.items() if k != "alarm_high_temp_trip")


def test_stale_threshold_follows_options():
    sheet = monitoring_sheet(CATALOG, RECORD, resolve_limits({"stale_minutes": 15}))
    fresh = by_id(sheet)["fresh_swt"]["params"]
    assert fresh["stale_after_s"] == 900
    assert "15 min" in fresh["justification"]


def test_unbound_equipment_is_rejected():
    with pytest.raises(ValueError):
        monitoring_sheet(CATALOG, hx())


async def test_ws_monitoring_sheet(hass, hass_ws_client, monkeypatch):
    from aiohttp.resolver import ThreadedResolver
    from homeassistant.components import websocket_api

    from custom_components.bms_equipment_builder import DOMAIN, Inventory, ws_monitoring_sheet

    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    inventory = Inventory(hass, CATALOG)
    inventory.items["hx_9"] = {**RECORD, "revision": 1}
    hass.data[DOMAIN] = {"inventory": inventory, "active": True}
    websocket_api.async_register_command(hass, ws_monitoring_sheet)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": DOMAIN + "/monitoring_sheet", "equipment_id": "hx_9"})
    reply = await client.receive_json()
    assert reply["success"], reply
    assert reply["result"]["id"] == "mon_hx_9"
    assert {b["type"] for b in reply["result"]["blocks"]} <= MONITORING_BLOCKS
    await client.send_json_auto_id({"type": DOMAIN + "/monitoring_sheet", "equipment_id": "nope"})
    assert not (await client.receive_json())["success"]
