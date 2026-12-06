"""1.4.0: live point health, unit checks, shared bindings, revision history, points schedule."""

import csv
import io

import pytest
from aiohttp.resolver import ThreadedResolver

from custom_components.bms_equipment_builder import (
    DOMAIN,
    Inventory,
    ws_delete,
    ws_history,
    ws_list,
    ws_points_schedule,
    ws_restore_revision,
    ws_save,
)
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import (
    SCHEDULE_COLUMNS,
    STALE_SECONDS,
    clean_record,
    live_checks,
    points_schedule,
    template_by_id,
)

CATALOG = load_catalog()
HX = template_by_id(CATALOG, "hx_leadlag")


def hx(equipment_id, **bindings):
    record = {
        "id": equipment_id,
        "name": equipment_id.upper(),
        "template_id": "hx_leadlag",
        "protocol": "ha_entity",
        "bindings": {tag: {"entity_id": eid} for tag, eid in bindings.items()},
    }
    return clean_record(record, CATALOG)


def live(state="150", unit="°F", age=10):
    return {"state": state, "unit": unit, "age": age}


def messages(result, tag):
    return [i["message"] for i in result["issues"] if i["point"] == tag]


def test_offline_stale_and_units():
    record = hx(
        "hx_a",
        SWT="sensor.a_swt",
        RWT="sensor.a_rwt",
        OAT="sensor.oat",
        WATER_SP="number.a_sp",
        WATER_DP="sensor.a_dp",
    )
    states = {
        "sensor.a_swt": live(unit="°C"),
        "sensor.a_rwt": live(state="unavailable"),
        "sensor.oat": live(unit="°F", age=STALE_SECONDS + 600),
        "number.a_sp": live(unit="°F", age=STALE_SECONDS * 10),
        "sensor.a_dp": live(state="5", unit=None),
    }
    result = live_checks(record, HX, states, {})
    assert result["health"] == {"online": 3, "offline": 1, "stale": 1}
    assert messages(result, "WATER_DP") == ["Entity reports no unit; template expects psi"]
    assert messages(result, "RWT") == ["Entity is unavailable"]
    assert messages(result, "SWT") == ["Entity reports °C; template expects °F"]
    assert messages(result, "OAT") == ["No update for 70 min"]
    # Setpoints rarely change: never reported as stale; matching unit is offered for review.
    assert messages(result, "WATER_SP") == []
    assert set(result["unit_matches"]) == {"OAT", "WATER_SP"}


def test_shared_bindings():
    record = hx("hx_a", OAT="sensor.oat", SWT="sensor.shared", RWT="sensor.shared")
    shared = {
        "sensor.oat": [("hx_a", "OAT"), ("hx_b", "OAT"), ("ahu_1", "OAT")],
        "sensor.shared": [("hx_a", "SWT"), ("hx_a", "RWT"), ("hx_b", "SWT")],
    }
    result = live_checks(record, HX, {}, shared)
    assert messages(result, "OAT") == []  # one building OAT sensor for many units is expected
    assert messages(result, "SWT") == ["Entity is also bound to hx_b/SWT"]
    assert messages(result, "RWT") == [
        "Same entity is also bound to SWT in this equipment",
        "Entity is also bound to hx_b/SWT",
    ]
    # Same OAT entity used as a different point elsewhere is flagged.
    elsewhere = live_checks(record, HX, {}, {"sensor.oat": [("hx_b", "SWT")]})
    assert messages(elsewhere, "OAT") == ["Entity is also bound to hx_b/SWT"]


def test_points_schedule_csv():
    first = hx("hx_a", SWT="sensor.a_swt")
    first["name"] = "=HYPERLINK(1)"
    archived = dict(hx("hx_z", SWT="sensor.z"), archived=True)
    states = {"sensor.a_swt": live(state="-40"), "sensor.a_rwt": live(state="-1+cmd")}
    first["bindings"]["RWT"] = {**first["bindings"]["SWT"], "entity_id": "sensor.a_rwt"}
    text = points_schedule([archived, first], CATALOG, states, {})
    rows = list(csv.reader(io.StringIO(text)))
    assert tuple(rows[0]) == SCHEDULE_COLUMNS
    body = [dict(zip(SCHEDULE_COLUMNS, row, strict=True)) for row in rows[1:]]
    assert len(body) == len(HX["points"])  # archived equipment excluded
    swt = next(r for r in body if r["tag"] == "SWT")
    assert swt["equipment_name"] == "'=HYPERLINK(1)"  # formula neutralised
    assert swt["live_state"] == "-40"  # plain negative numbers stay numeric
    rwt = next(r for r in body if r["tag"] == "RWT")
    assert rwt["live_state"] == "'-1+cmd"  # formula-like text is neutralised
    assert swt["entity_id"] == "sensor.a_swt" and swt["unit_verified"] == "no"
    assert next(r for r in body if r["tag"] == "OAT")["point_status"] == "No source assigned"


@pytest.fixture
async def client(hass, hass_ws_client, monkeypatch):
    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    inv = Inventory(hass, CATALOG)
    hass.data[DOMAIN] = {"inventory": inv, "active": True}
    from homeassistant.components import websocket_api

    for command in (
        ws_delete,
        ws_history,
        ws_list,
        ws_points_schedule,
        ws_restore_revision,
        ws_save,
    ):
        websocket_api.async_register_command(hass, command)
    return inv, await hass_ws_client(hass)


async def call(ws, op, **payload):
    await ws.send_json_auto_id({"type": DOMAIN + "/" + op, **payload})
    response = await ws.receive_json()
    assert response["success"], response
    return response["result"]


async def test_live_health_in_list(hass, client):
    _, ws = client
    hass.states.async_set("sensor.a_swt", "171", {"unit_of_measurement": "°F"})
    hass.states.async_set("sensor.a_rwt", "unavailable")
    record = {"id": "hx_a", "name": "HX A", "template_id": "hx_leadlag"}
    record["bindings"] = {
        "SWT": {"entity_id": "sensor.a_swt"},
        "RWT": {"entity_id": "sensor.a_rwt"},
    }
    await call(ws, "save", equipment=record, expected_revision=0)
    item = (await call(ws, "list"))["items"][0]
    assert item["readiness"]["health"] == {"online": 1, "offline": 1, "stale": 0}
    assert item["readiness"]["unit_matches"] == ["SWT"]
    schedule = await call(ws, "points_schedule")
    assert schedule["filename"].startswith("bms-points-schedule-")
    assert "sensor.a_swt,171,°F" in schedule["content"]


async def test_history_and_restore(hass, client):
    inv, ws = client
    base = {"id": "hx_a", "name": "HX A", "template_id": "hx_leadlag"}
    await call(ws, "save", equipment=base, expected_revision=0)
    await call(ws, "save", equipment=dict(base, name="HX A renamed"), expected_revision=1)

    history = await call(ws, "history", equipment_id="hx_a")
    assert history["current_revision"] == 2
    assert [(r["revision"], r["name"]) for r in history["revisions"]] == [
        (2, "HX A renamed"),
        (1, "HX A"),
    ]

    restored = await call(
        ws, "restore_revision", equipment_id="hx_a", revision=1, expected_revision=2
    )
    assert (restored["revision"], restored["name"]) == (3, "HX A")

    # A deleted record can be re-created from its history.
    await call(ws, "save", equipment=dict(base, archived=True), expected_revision=3)
    await call(ws, "delete", equipment_id="hx_a", expected_revision=4)
    assert (await call(ws, "history", equipment_id="hx_a"))["current_revision"] is None
    back = await call(ws, "restore_revision", equipment_id="hx_a", revision=3, expected_revision=0)
    assert (back["revision"], back["name"], back["archived"]) == (1, "HX A", False)

    # History survives a reload and seeds a baseline for records saved before 1.4.0.
    await inv.history_store.async_save({"equipment": {}})
    await inv.load_history()
    assert [e["user"] for e in inv.history["hx_a"]] == ["baseline"]


async def test_binding_index_keeps_drafts_archives_and_live_state(hass):
    from custom_components.bms_equipment_builder import _live_context

    inv = Inventory(hass, CATALOG)
    await inv.save(hx("hx_a", SWT="sensor.shared"), 0)
    await inv.save(hx("hx_b", RWT="sensor.shared"), 0)
    archived = await inv.save(dict(hx("hx_c", SWT="sensor.archived"), archived=True), 0)
    draft = hx("hx_d", SWT="sensor.draft")
    for eid in ("sensor.shared", "sensor.archived", "sensor.draft", "sensor.unrelated"):
        hass.states.async_set(eid, "0")
    ctx = _live_context(hass, inv, draft)
    assert set(ctx["entities"]) == {"sensor.shared", "sensor.archived", "sensor.draft"}
    assert ctx["shared"] == {"sensor.shared": [("hx_a", "SWT"), ("hx_b", "RWT")]}
    hass.states.async_set("sensor.shared", "unavailable")
    assert _live_context(hass, inv)["states"]["sensor.shared"]["state"] == "unavailable"
    await inv.delete(archived["id"], archived["revision"])
    hass.states.async_remove("sensor.shared")
    assert not _live_context(hass, inv)["entities"]
    assert inv.binding_index()[0] == {"sensor.shared"}


def test_stale_follows_the_source_not_the_value():
    record = hx(
        "hx_s", SWT="sensor.s_swt", RWT="sensor.s_rwt", OAT="sensor.s_oat", WATER_DP="sensor.s_dp"
    )
    old = STALE_SECONDS + 600
    states = {
        # Steady value, but its device reported something else a moment ago: alive.
        "sensor.s_swt": {**live(age=old), "silent": 5, "silent_scope": "device"},
        # The whole device has been quiet: stale, and the message says so.
        "sensor.s_rwt": {**live(age=old), "silent": old, "silent_scope": "device"},
        # Push integration without a device: no heartbeat to judge, never stale by age.
        "sensor.s_oat": {**live(age=old * 10), "silent": None, "silent_scope": "push"},
        # Device with no live entity at all.
        "sensor.s_dp": {
            **live(state="5", unit="psi", age=old),
            "silent": float("inf"),
            "silent_scope": "device",
        },
    }
    result = live_checks(record, HX, states, {})
    assert result["health"] == {"online": 2, "offline": 0, "stale": 2}
    assert messages(result, "SWT") == []
    assert messages(result, "RWT") == ["No update from its device for 70 min"]
    assert "No update" not in " ".join(messages(result, "OAT"))
    assert messages(result, "WATER_DP") == ["Its device has no live entity"]


async def test_live_context_uses_the_device_heartbeat(hass, freezer):
    from datetime import timedelta

    from homeassistant.helpers import device_registry as dr, entity_registry as er
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.bms_equipment_builder import _live_context

    entry = MockConfigEntry(domain="demo")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("demo", "hx_dev")}
    )
    ents = er.async_get(hass)
    for uid in ("swt", "heartbeat"):
        ents.async_get_or_create(
            "sensor",
            "demo",
            uid,
            device_id=device.id,
            config_entry=entry,
            suggested_object_id=f"dev_{uid}",
        )
    ents.async_get_or_create("sensor", "demo", "loose", suggested_object_id="loose")

    inv = Inventory(hass, CATALOG)
    await inv.save(hx("hx_dev", SWT="sensor.dev_swt", RWT="sensor.loose"), 0)
    start = dt_util.utcnow()
    hass.states.async_set("sensor.dev_swt", "150")
    hass.states.async_set("sensor.dev_heartbeat", "1")
    hass.states.async_set("sensor.loose", "140")

    freezer.move_to(start + timedelta(seconds=STALE_SECONDS + 600))
    hass.states.async_set("sensor.dev_heartbeat", "2")  # the device is still talking
    ctx = _live_context(hass, inv)["states"]
    assert ctx["sensor.dev_swt"]["age"] > STALE_SECONDS
    assert ctx["sensor.dev_swt"]["silent"] < 1 and ctx["sensor.dev_swt"]["silent_scope"] == "device"
    # 'demo' has no loaded integration here: treated as polling, entity age is kept.
    assert ctx["sensor.loose"]["silent_scope"] == "entity"
    assert ctx["sensor.loose"]["silent"] > STALE_SECONDS

    freezer.move_to(start + timedelta(seconds=2 * STALE_SECONDS + 1200))
    ctx = _live_context(hass, inv)["states"]
    assert ctx["sensor.dev_swt"]["silent"] > STALE_SECONDS  # whole device quiet now


def test_not_applicable_points_leave_the_totals():
    import pytest as _pytest

    from custom_components.bms_equipment_builder.insights import safety_coverage
    from custom_components.bms_equipment_builder.model import readiness

    record = hx("hx_na", SWT="sensor.na_swt")
    record = clean_record(
        dict(
            record,
            not_applicable={"PUMP_B_CMD": "single pump unit", "HIGH_TEMP_TRIP": "none fitted"},
        ),
        CATALOG,
    )
    assert record["not_applicable"] == {
        "PUMP_B_CMD": "single pump unit",
        "HIGH_TEMP_TRIP": "none fitted",
    }
    ready = readiness(record, HX)
    assert ready["total"] == len(HX["points"]) - 2 and ready["not_applicable"] == 2
    assert not [i for i in ready["issues"] if i["point"] in record["not_applicable"]]
    cov = safety_coverage(record, HX)
    assert (
        cov["total"] == 0 and cov["not_applicable"] == ["HIGH_TEMP_TRIP"] and cov["missing"] == []
    )

    with _pytest.raises(ValueError, match="cannot be marked"):
        clean_record(dict(record, not_applicable={"SWT": "no sensor"}), CATALOG)
    with _pytest.raises(ValueError, match="reason"):
        clean_record(dict(record, not_applicable={"LEAD": ""}), CATALOG)
    with _pytest.raises(ValueError, match="not in the template"):
        clean_record(dict(record, not_applicable={"NOPE": "x y z"}), CATALOG)


def test_patch_marks_and_clears_not_applicable():
    from custom_components.bms_equipment_builder import apply_patch

    record = clean_record(hx("hx_np", SWT="sensor.np_swt"), CATALOG)
    merged = apply_patch(record, {"not_applicable": {"LEAD": "fixed lead pump"}})
    assert clean_record(merged, CATALOG)["not_applicable"] == {"LEAD": "fixed lead pump"}
    cleared = apply_patch(clean_record(merged, CATALOG), {"not_applicable": {"LEAD": None}})
    assert clean_record(cleared, CATALOG)["not_applicable"] == {}
