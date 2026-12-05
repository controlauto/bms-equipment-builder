"""1.5.0 over WebSocket: insights in /list and inventory-wide suggestions."""

import pytest
from aiohttp.resolver import ThreadedResolver

from custom_components.bms_equipment_builder import (
    DOMAIN,
    Inventory,
    ws_list,
    ws_save,
    ws_suggest_all,
)
from custom_components.bms_equipment_builder.catalog import load_catalog


@pytest.fixture
async def ws(hass, hass_ws_client, monkeypatch):
    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    hass.data[DOMAIN] = {"inventory": Inventory(hass, load_catalog()), "active": True}
    from homeassistant.components import websocket_api

    for command in (ws_list, ws_save, ws_suggest_all):
        websocket_api.async_register_command(hass, command)
    return await hass_ws_client(hass)


async def call(ws, op, **payload):
    await ws.send_json_auto_id({"type": DOMAIN + "/" + op, **payload})
    response = await ws.receive_json()
    assert response["success"], response
    return response["result"]


async def test_list_carries_insights_and_safety(hass, ws):
    hass.states.async_set("sensor.hx9_swt", "-40", {"unit_of_measurement": "°F"})
    record = {
        "id": "hx9",
        "name": "HX-9",
        "template_id": "hx_leadlag",
        "bindings": {"SWT": {"entity_id": "sensor.hx9_swt"}},
    }
    await call(ws, "save", equipment=record, expected_revision=0)
    item = (await call(ws, "list"))["items"][0]
    insights = item["insights"]
    assert insights["counts"] == {"critical": 0, "warning": 1, "info": 0}
    assert insights["findings"][0]["rule"] == "sensor_implausible"
    assert insights["safety"] == {"total": 1, "mapped": 0, "missing": ["HIGH_TEMP_TRIP"]}


async def test_suggest_all_respects_other_equipment(hass, ws):
    hass.states.async_set(
        "sensor.hx9_supply_water_temperature",
        "150",
        {"unit_of_measurement": "°F", "friendly_name": "HX9 Supply Water Temperature"},
    )
    hass.states.async_set(
        "sensor.hx9_return_water_temperature",
        "130",
        {"unit_of_measurement": "°F", "friendly_name": "HX9 Return Water Temperature"},
    )
    await call(
        ws,
        "save",
        equipment={"id": "hx9", "name": "HX-9", "template_id": "hx_leadlag"},
        expected_revision=0,
    )
    result = await call(ws, "suggest_all")
    rows = {r["tag"]: r for r in result["equipment"][0]["rows"]}
    assert rows["SWT"]["candidates"][0]["entity_id"] == "sensor.hx9_supply_water_temperature"
    assert rows["RWT"]["unique"] and result["totals"]["confident"] >= 2
    # Once another equipment owns the entity it is no longer offered.
    other = {
        "id": "hx9b",
        "name": "Other",
        "template_id": "hx_leadlag",
        "bindings": {"SWT": {"entity_id": "sensor.hx9_supply_water_temperature"}},
    }
    await call(ws, "save", equipment=other, expected_revision=0)
    result = await call(ws, "suggest_all")
    hx9 = next(e for e in result["equipment"] if e["id"] == "hx9")
    assert "SWT" not in {r["tag"] for r in hx9["rows"]}
