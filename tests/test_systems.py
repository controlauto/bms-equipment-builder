"""1.10.0: systems of two or more saved equipment (synthetic equipment only)."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bms_equipment_builder import DOMAIN, views
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import template_by_id
from custom_components.bms_equipment_builder.systems import clean_system

CATALOG = load_catalog()
NOW = "2026-12-05T00:00:00+00:00"


def eq(eid, template_id, tags, archived=False):
    return {
        "schema_version": 1,
        "project": "HA-BMS",
        "id": eid,
        "name": eid.upper().replace("_", "-"),
        "template_id": template_id,
        "location": "",
        "lifecycle": "existing",
        "protocol": "unassigned",
        "controller": {},
        "notes": "",
        "bindings": {t: {"entity_id": f"sensor.{eid}_{t.lower()}"} for t in tags},
        "checks": {},
        "alarm_reviews": {},
        "trend_points": [],
        "monitor_entities": [],
        "dashboard_url": "",
        "archived": archived,
        "revision": 3,
        "created": NOW,
        "updated": NOW,
    }


ITEMS = {
    "hx_1": eq("hx_1", "hx_steam", ["SWT", "RWT", "PUMP_A_PROOF"]),
    "hx_2": eq("hx_2", "hx_steam", ["SWT", "RWT", "PUMP_A_PROOF"]),
    "ahu_1": eq("ahu_1", "ahu_heat", ["SAT", "MAT", "SF_PROOF"]),
    "old_1": eq("old_1", "ahu_heat", ["SAT"], archived=True),
}

LINK = {
    "from": {"equipment": "hx_1", "port": "secondary_supply_out"},
    "to": {"equipment": "ahu_1", "port": "heating_coil_supply_in"},
    "medium": "hot_water",
    "confirmed": True,
}


def system(**kw):
    return {"id": "plant_1", "name": "Plant 1", "members": ["hx_1", "hx_2", "ahu_1"], **kw}


def test_valid_system_keeps_order_and_confirmed_connection():
    s = clean_system(system(connections=[LINK]), ITEMS, CATALOG)
    assert s["members"] == ["hx_1", "hx_2", "ahu_1"]
    assert s["connections"] == [LINK]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"members": ["hx_1"]}, "between 2"),
        ({"members": ["hx_1", "hx_1"]}, "only once"),
        ({"members": ["hx_1", "old_1"]}, "archived"),
        ({"members": ["hx_1", "nope"]}, "not found"),
        ({"connections": [{**LINK, "confirmed": False}]}, "confirmed explicitly"),
        (
            {"connections": [{k: v for k, v in LINK.items() if k != "confirmed"}]},
            "confirmed explicitly",
        ),
        (
            {"connections": [{**LINK, "to": {"equipment": "ahu_1", "port": "supply_air_out"}}]},
            "outlet to an inlet",
        ),
        (
            {"connections": [{**LINK, "from": {"equipment": "hx_1", "port": "steam_in"}}]},
            "outlet to an inlet",
        ),
        (
            {"connections": [{**LINK, "to": {"equipment": "ahu_1", "port": "return_air_in"}}]},
            "Medium mismatch",
        ),
        (
            {
                "connections": [
                    {**LINK, "to": {"equipment": "ahu_1", "port": "cooling_coil_supply_in"}}
                ]
            },
            "no port",
        ),
        (
            {"connections": [{**LINK, "to": {"equipment": "hx_1", "port": "secondary_return_in"}}]},
            "two different",
        ),
        ({"connections": [LINK, LINK]}, "Duplicate"),
        ({"id": "Bad Id"}, "System ID"),
    ],
)
def test_invalid_systems_are_rejected(change, message):
    with pytest.raises(ValueError, match=message):
        clean_system(system(**change), ITEMS, CATALOG)


def members():
    return [
        (ITEMS[e], template_by_id(CATALOG, ITEMS[e]["template_id"]))
        for e in ("hx_1", "hx_2", "ahu_1")
    ]


def drawings():
    return {r["id"]: (views.generic_drawing(r, t), None) for r, t in members()}


def test_without_connections_the_equipment_is_grouped():
    s = clean_system(system(), ITEMS, CATALOG)
    over = views.system_overview(s, members())
    assert "Grouped · no confirmed connections" in over["svg"]
    assert "<path" not in over["svg"]
    linked = views.system_overview(
        clean_system(system(connections=[LINK]), ITEMS, CATALOG), members()
    )
    assert "Grouped" not in linked["svg"] and linked["svg"].count("<path") == 1


def test_dashboard_has_overview_and_one_tab_per_equipment_without_crossing():
    s = clean_system(system(connections=[LINK]), ITEMS, CATALOG)
    config = views.system_config(
        s, members(), drawings(), {"hx_1": "sensor.hx_1_health"}, "bms-sys-plant-1"
    )
    assert [v["path"] for v in config["views"]] == ["system", "hx_1", "hx_2", "ahu_1"]
    for view in config["views"][1:]:
        text = json.dumps(view)
        own = view["path"]
        others = [e for e in ("hx_1", "hx_2", "ahu_1") if e != own]
        assert f"sensor.{own}_" in text
        assert not any(f"sensor.{o}_" in text for o in others)  # same template, no entity crossing
    nav = [
        e["tap_action"]["navigation_path"]
        for e in config["views"][0]["cards"][0]["cards"][1]["elements"]
        if e.get("tap_action", {}).get("action") == "navigate"
    ]
    assert nav == ["/bms-sys-plant-1/hx_1", "/bms-sys-plant-1/hx_2", "/bms-sys-plant-1/ahu_1"]
    for word in ("call-service", "perform-action", "toggle", "javascript"):
        assert word not in json.dumps(config)


def test_mixed_families_and_two_of_the_same_template():
    s = clean_system({"id": "pair", "name": "Pair", "members": ["hx_1", "hx_2"]}, ITEMS, CATALOG)
    config = views.system_config(s, members()[:2], drawings(), {}, "bms-sys-pair")
    assert [v["path"] for v in config["views"]] == ["system", "hx_1", "hx_2"]


@pytest.fixture
def custom(enable_custom_integrations):
    return


async def setup(hass, hass_storage, items):
    hass_storage[f"{DOMAIN}.inventory"] = {
        "version": 1,
        "key": f"{DOMAIN}.inventory",
        "data": {"items": items},
    }
    hass.config.components.update({"frontend", "panel_custom", "websocket_api", "http"})
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    hass.data["frontend_extra_module_url"] = set()
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="BMS Equipment Builder")
    entry.add_to_hass(hass)
    with (
        patch("homeassistant.components.panel_custom.async_register_panel", AsyncMock()),
        patch("homeassistant.components.frontend.async_remove_panel"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return hass.data[DOMAIN]["inventory"]


async def test_systems_store_is_separate_and_records_keep_revisions(hass, hass_storage, custom):
    inv = await setup(hass, hass_storage, {k: v for k, v in ITEMS.items()})
    assert {k: v["revision"] for k, v in inv.items.items()} == {k: 3 for k in ITEMS}
    saved = await inv.save_system(system(connections=[LINK]), 0)
    assert saved["revision"] == 1
    with pytest.raises(ValueError, match="Revision conflict"):
        await inv.save_system(system(), 0)
    assert hass_storage[f"{DOMAIN}.systems"]["data"]["systems"]["plant_1"]["members"] == [
        "hx_1",
        "hx_2",
        "ahu_1",
    ]
    assert {k: v["revision"] for k, v in inv.items.items()} == {k: 3 for k in ITEMS}
    assert "systems" not in json.dumps(hass_storage[f"{DOMAIN}.inventory"])
    await inv.delete_system("plant_1", 1)
    assert inv.systems == {}


async def test_ws_preview_save_and_equipment_dashboard(
    hass, hass_storage, hass_ws_client, monkeypatch
):
    from aiohttp.resolver import ThreadedResolver

    from homeassistant.components import websocket_api

    from custom_components.bms_equipment_builder import (
        Inventory,
        ws_dashboard_preview,
        ws_system_delete,
        ws_system_preview,
        ws_system_save,
        ws_systems,
    )

    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    hass_storage[f"{DOMAIN}.inventory"] = {
        "version": 1,
        "key": f"{DOMAIN}.inventory",
        "data": {"items": {k: v for k, v in ITEMS.items()}},
    }
    inv = Inventory(hass, CATALOG)
    await inv.load()
    await inv.load_systems()
    hass.data[DOMAIN] = {"inventory": inv, "active": True}
    for command in (
        ws_dashboard_preview,
        ws_system_delete,
        ws_system_preview,
        ws_system_save,
        ws_systems,
    ):
        websocket_api.async_register_command(hass, command)
    client = await hass_ws_client(hass)

    async def call(kind, **payload):
        await client.send_json_auto_id({"type": f"{DOMAIN}/{kind}", **payload})
        return await client.receive_json()

    reply = await call("system_preview", system=system())
    assert reply["success"], reply
    result = reply["result"]
    assert result["url_path"] == "bms-sys-plant-1"
    assert [c["id"] for c in result["composition"]] == ["hx_1", "hx_2", "ahu_1"]
    assert result["overview"].startswith("data:image/svg+xml;base64,")
    assert set(result["pid"]) == {"hx_1", "hx_2", "ahu_1"}
    assert result["operable"] is False
    inv.options = {"settings_views": True, "locked_equipment": "hx_1 hx_2"}
    reply = await call("system_preview", system=system())
    assert reply["success"] and reply["result"]["operable"] is True
    inv.options = {"settings_views": True, "locked_equipment": "hx_1 hx_2 ahu_1"}
    reply = await call("system_preview", system=system())
    assert reply["success"] and reply["result"]["operable"] is False
    inv.options = {}
    reply = await call("system_preview", system=system(connections=[{**LINK, "confirmed": False}]))
    assert not reply["success"]
    reply = await call("system_save", system=system(connections=[LINK]), expected_revision=0)
    assert reply["success"] and reply["result"]["revision"] == 1
    assert (await call("systems"))["result"]["systems"][0]["id"] == "plant_1"
    reply = await call("dashboard_preview", equipment_id="hx_1")
    assert reply["success"], reply
    cfg = reply["result"]["config"]
    assert [v["path"] for v in cfg["views"]] == ["overview"]
    assert reply["result"]["pid"]["source"] is None  # no existing drawing: generic P&ID
    statuses = {r["tag"]: r["status"] for r in reply["result"]["pid"]["review"]}
    assert statuses["SWT"] == "template" and statuses["VALVE_CMD"] == "unmapped"
    reply = await call("system_delete", system_id="plant_1", expected_revision=1)
    assert reply["success"]
