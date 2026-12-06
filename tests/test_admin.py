"""1.12.0: administrative commands for MCP clients (synthetic equipment only)."""

import asyncio
import inspect
import re

import pytest
from aiohttp.resolver import ThreadedResolver
from homeassistant.components import websocket_api

import custom_components.bms_equipment_builder as integration
from custom_components.bms_equipment_builder import DOMAIN, Inventory, admin
from custom_components.bms_equipment_builder.catalog import load_catalog

CATALOG = load_catalog()
NOW = "2026-12-05T00:00:00+00:00"


def eq(eid, name, **bindings):
    return {
        "schema_version": 1,
        "project": "HA-BMS",
        "id": eid,
        "name": name,
        "template_id": "hx_steam",
        "location": "Plant room",
        "lifecycle": "existing",
        "protocol": "ha_entity",
        "controller": {},
        "notes": "",
        "bindings": {t: {"protocol": "ha_entity", "entity_id": e} for t, e in bindings.items()},
        "checks": {},
        "alarm_reviews": {},
        "trend_points": [],
        "monitor_entities": [],
        "dashboard_url": "",
        "archived": False,
        "revision": 1,
        "created": NOW,
        "updated": NOW,
    }


ITEMS = {
    "hx_1": eq(
        "hx_1",
        "HX-1",
        SWT="sensor.hx1_swt",
        RWT="sensor.hx1_rwt",
        VALVE_CMD="sensor.hx1_valve",
        PUMP_A_AMPS="sensor.hx1_amps",
        WATER_DP="sensor.hx1_missing",
    ),
    "hx_2": {**eq("hx_2", "HX-2 old", SWT="sensor.hx2_swt"), "archived": True},
}


def registered():
    """All command names this integration registers."""
    names = set()
    for obj in [*vars(integration).values(), *vars(admin).values()]:
        schema = getattr(obj, "_ws_schema", None)
        if schema:
            for key, value in schema.schema.items() if hasattr(schema, "schema") else []:
                if str(key) == "type":
                    names.add(value.split("/", 1)[1] if isinstance(value, str) else str(value))
        command = getattr(obj, "_ws_command", None)
        if isinstance(command, str) and command.startswith(DOMAIN + "/"):
            names.add(command.split("/", 1)[1])
    return names


def test_every_command_is_classified_once():
    names = registered()
    assert names, "could not discover registered commands"
    reads, writes = set(admin.READ_COMMANDS), set(admin.WRITE_COMMANDS)
    assert not reads & writes
    assert names == reads | writes, names ^ (reads | writes)


def test_admin_module_never_schedules_work():
    source = inspect.getsource(admin)
    for pattern in (
        "async_track_time",
        "call_later",
        "async_call_later",
        "track_point_in",
        "create_task",
        "async_create_background_task",
        "DataUpdateCoordinator",
    ):
        assert pattern not in source, pattern


@pytest.fixture
async def setup(hass, hass_storage, monkeypatch):
    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    hass_storage[f"{DOMAIN}.inventory"] = {
        "version": 1,
        "key": f"{DOMAIN}.inventory",
        "data": {"items": dict(ITEMS)},
    }
    inv = Inventory(hass, CATALOG)
    await inv.load()
    await inv.load_audit()
    hass.data[DOMAIN] = {"inventory": inv, "active": True}
    for command in (integration.ws_list, integration.ws_patch, *admin.COMMANDS):
        websocket_api.async_register_command(hass, command)
    hass.states.async_set("sensor.hx1_swt", "141.2", {"unit_of_measurement": "°F"})
    hass.states.async_set("sensor.hx1_rwt", "unavailable")
    hass.states.async_set("sensor.hx1_valve", "0", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.hx1_amps", "6.8", {"unit_of_measurement": "A"})
    return inv


async def call(client, kind, **payload):
    await client.send_json_auto_id({"type": f"{DOMAIN}/{kind}", **payload})
    return await client.receive_json()


async def test_non_admin_is_refused(hass, setup, hass_ws_client, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    for kind, payload in (
        ("info", {}),
        ("list", {}),
        ("points_status", {"equipment_id": "hx_1"}),
        ("diagnostics", {}),
        ("dashboard_plan", {"equipment_id": "hx_1"}),
        ("capture_evidence", {"equipment_id": "hx_1", "test_id": "T1", "expected_revision": 1}),
        ("patch", {"equipment_id": "hx_1", "expected_revision": 1, "changes": {"notes": "x"}}),
    ):
        reply = await call(client, kind, **payload)
        assert not reply["success"] and reply["error"]["code"] == "unauthorized", (kind, reply)
    assert setup.items["hx_1"]["revision"] == 1


async def test_info_and_list_filters(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    info = (await call(client, "info"))["result"]
    assert "points_status" in info["read_commands"] and "patch" in info["write_commands"]
    everything = (await call(client, "list"))["result"]
    assert {i["id"] for i in everything["items"]} == {"hx_1", "hx_2"}
    active = (await call(client, "list", include_archived=False))["result"]
    assert [i["id"] for i in active["items"]] == ["hx_1"]
    found = (await call(client, "list", query="old"))["result"]
    assert [i["id"] for i in found["items"]] == ["hx_2"]


async def test_points_status_distinguishes_every_case(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    result = (await call(client, "points_status", equipment_id="hx_1"))["result"]
    points = {p["tag"]: p for p in result["points"]}
    assert points["SWT"]["status"] == "ok" and points["SWT"]["kind"] == "feedback"
    assert points["RWT"]["status"] == "unavailable"
    assert points["VALVE_CMD"]["kind"] == "command" and points["VALVE_CMD"]["zero"] is True
    assert points["VALVE_CMD"]["status"] == "ok" and points["VALVE_CMD"]["value"] == "0"
    assert points["WATER_DP"]["status"] == "missing"
    assert points["VALVE_FB"]["status"] == "unmapped" and points["VALVE_FB"]["entity_id"] is None
    assert result["counts"]["unmapped"] >= 1


async def test_capture_evidence_checks_revision_and_keeps_result(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    stale = await call(
        client, "capture_evidence", equipment_id="hx_1", test_id="T1", expected_revision=9
    )
    assert not stale["success"] and "Revision conflict" in stale["error"]["message"]
    bad = await call(
        client, "capture_evidence", equipment_id="hx_1", test_id="NOPE", expected_revision=1
    )
    assert not bad["success"]
    ok = (
        await call(
            client, "capture_evidence", equipment_id="hx_1", test_id="T1", expected_revision=1
        )
    )["result"]
    assert ok["evidence"].startswith("Live snapshot ") and "SWT=141.2 °F" in ok["evidence"]
    assert "VALVE_CMD=0 %" in ok["evidence"]
    check = setup.items["hx_1"]["checks"]["T1"]
    assert check["result"] == "pending" and check["evidence"] == ok["evidence"]
    assert setup.items["hx_1"]["revision"] == 2
    assert setup.audit[-1]["action"] == "evidence captured (T1)"


async def test_patch_checks_and_archive_restore(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    r = await call(
        client,
        "patch",
        equipment_id="hx_1",
        expected_revision=1,
        changes={"checks": {"T1": {"result": "pass", "evidence": "Verified on site"}}},
    )
    assert r["success"], r
    assert setup.items["hx_1"]["checks"]["T1"] == {"result": "pass", "evidence": "Verified on site"}
    r = await call(
        client, "patch", equipment_id="hx_1", expected_revision=2, changes={"archived": True}
    )
    assert r["success"] and setup.audit[-1]["action"] == "archived"
    r = await call(
        client, "patch", equipment_id="hx_1", expected_revision=3, changes={"archived": False}
    )
    assert r["success"] and setup.audit[-1]["action"] == "restored"
    r = await call(
        client, "patch", equipment_id="hx_1", expected_revision=3, changes={"notes": "late"}
    )
    assert not r["success"]  # stale revision
    r = await call(
        client, "patch", equipment_id="hx_1", expected_revision=4, changes={"archived": "yes"}
    )
    assert not r["success"]


async def test_dashboard_plan_reports_existing_paths(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    plan = (await call(client, "dashboard_plan", equipment_id="hx_1"))["result"]
    assert plan["url_path"] == "bms-eq-hx-1" and plan["exists"] is False
    assert plan["create"]["require_admin"] is True and plan["views"] == [
        "overview",
        "settings",
        "trends",
        "configuration",
    ]
    assert plan["pid"]["review"]
    hass.data.setdefault("frontend_panels", {})["bms-eq-hx-1"] = object()
    taken = (await call(client, "dashboard_plan", equipment_id="hx_1"))["result"]
    assert taken["exists"] is True and taken["create"] is None
    archived = await call(client, "dashboard_plan", equipment_id="hx_2")
    assert not archived["success"]


async def test_diagnostics_and_no_new_timers(hass, setup, hass_ws_client):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN).add_to_hass(hass)
    client = await hass_ws_client(hass)
    await hass.async_block_till_done()
    before = len(asyncio.get_running_loop()._scheduled)
    for _ in range(3):
        diag = (await call(client, "diagnostics"))["result"]
        await call(client, "points_status", equipment_id="hx_1")
        await call(client, "dashboard_plan", equipment_id="hx_1")
        await call(client, "info")
    await hass.async_block_till_done()
    after = len(asyncio.get_running_loop()._scheduled)
    assert diag["inventory"]["count"] == 2
    assert after <= before, "admin commands must not leave timers behind"


def test_new_commands_require_admin():
    for fn in admin.COMMANDS:
        assert getattr(fn, "_ws_command", "").startswith(DOMAIN + "/")
    text = inspect.getsource(admin)
    assert len(re.findall(r"@websocket_api\.require_admin", text)) == len(admin.COMMANDS)
