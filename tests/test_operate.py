"""1.11.0: Operate mode (guarded writes) and entity editing with propagation."""

import json
from types import SimpleNamespace

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.bms_equipment_builder import Inventory, control, rename, views
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import template_by_id

CATALOG = load_catalog()
HX = template_by_id(CATALOG, "hx_steam")
NOW = "2026-12-05T00:00:00+00:00"


def st(state, **attrs):
    return SimpleNamespace(state=state, attributes=attrs)


def record(**extra):
    r = {
        "schema_version": 1,
        "project": "HA-BMS",
        "id": "hx_9",
        "name": "HX-9",
        "template_id": "hx_steam",
        "location": "",
        "lifecycle": "existing",
        "protocol": "ha_entity",
        "controller": {},
        "notes": "",
        "bindings": {
            "SWT": {"entity_id": "sensor.hx9_swt"},
            "PUMP_A_CMD": {"entity_id": "switch.hx9_pump_a"},
            "WATER_SP": {"entity_id": "number.hx9_sp"},
            "HIGH_TEMP_TRIP": {"entity_id": "switch.hx9_high_temp_trip"},
        },
        "checks": {},
        "alarm_reviews": {},
        "trend_points": [],
        "monitor_entities": [
            {"entity_id": "number.hx9_valve_kp", "label": "Valve Kp", "category": "setting"},
            {
                "entity_id": "number.hx9_high_supply_temperature_limit",
                "label": "High limit",
                "category": "setting",
            },
            {
                "entity_id": "number.hx9_ct_proof_amps",
                "label": "CT proof amps",
                "category": "setting",
            },
            {"entity_id": "select.hx9_mode", "label": "Mode", "category": "point"},
            {"entity_id": "switch.hx9_status_only", "label": "Status", "category": "status"},
        ],
        "dashboard_url": "",
        "archived": False,
        "revision": 1,
        "created": NOW,
        "updated": NOW,
    }
    r.update(extra)
    return r


STATES = {
    "switch.hx9_pump_a": st("off", friendly_name="HX-9 Pump A"),
    "number.hx9_sp": st("140", min=100, max=180, step=1),
    "number.hx9_valve_kp": st("0.5", min=0, max=5, step=0.1),
    "number.hx9_high_supply_temperature_limit": st("200", min=150, max=250),
    "number.hx9_ct_proof_amps": st("2", min=0, max=10),
    "select.hx9_mode": st("auto", options=["auto", "manual"]),
    "switch.hx9_high_temp_trip": st("off"),
}


def test_only_commands_setpoints_and_settings_are_writable():
    items = {i["entity_id"]: i for i in control.writable_points(record(), HX, STATES)}
    assert set(items) == {
        "switch.hx9_pump_a",
        "number.hx9_sp",
        "number.hx9_valve_kp",
        "select.hx9_mode",
    }
    assert items["number.hx9_sp"]["min"] == 100 and items["select.hx9_mode"]["options"] == [
        "auto",
        "manual",
    ]


def test_locked_and_archived_equipment_is_never_writable():
    assert control.writable_points(record(), HX, STATES, locked={"hx_9"}) == []
    assert control.writable_points(record(archived=True), HX, STATES) == []


@pytest.mark.parametrize(
    "name",
    [
        "switch.unit_interlock",
        "number.unit_high_supply_temperature_limit",
        "number.unit_steam_valve_trip",
        "number.unit_high_pressure_alarm",
        "number.unit_freeze_setpoint",
        "number.unit_ct_proof_amps",
        "number.unit_pump_proof_delay",
        "input_number.tank_level_low_low_sp",
        "input_number.tank_level_high_sp",
        "input_number.tank_dp_level_zero",
        "switch.unit_e_stop",
        "number.unit_auto_reset",
    ],
)
def test_protection_functions_are_recognised(name):
    assert control.protected(name)


@pytest.mark.parametrize(
    "name",
    [
        "number.unit_valve_kp",
        "number.unit_rate_limit",
        "switch.unit_enable",
        "number.unit_manual_valve",
        "number.unit_supply_setpoint",
        "switch.unit_fan_override",
    ],
)
def test_operating_settings_are_not_protected(name):
    assert not control.protected(name)


def test_plans_validate_values():
    items = {i["entity_id"]: i for i in control.writable_points(record(), HX, STATES)}
    assert control.plan(items["switch.hx9_pump_a"], "toggle")[1:] == (
        "turn_on",
        {"entity_id": "switch.hx9_pump_a"},
        "on",
    )
    assert control.plan(items["number.hx9_sp"], "set", "150")[2]["value"] == 150.0
    for bad in ("99", "181", "abc", "nan"):
        with pytest.raises(control.WriteRefused):
            control.plan(items["number.hx9_sp"], "set", bad)
    with pytest.raises(control.WriteRefused):
        control.plan(items["select.hx9_mode"], "set", "boost")


async def test_write_calls_the_service_and_records_old_and_new(hass, hass_storage):
    inv = Inventory(hass, CATALOG)
    inv.items = {"hx_9": record()}
    calls = []

    async def handler(call):
        calls.append((call.service, dict(call.data), call.context.user_id))

    hass.services.async_register("number", "set_value", handler)
    hass.states.async_set("number.hx9_sp", "140", {"min": 100, "max": 180, "step": 1})
    result = await control.write(
        hass, inv, "hx_9", "number.hx9_sp", "set", 150, {"id": "u1", "name": "Admin"}
    )
    assert result == {"entity_id": "number.hx9_sp", "old": "140", "new": "150"}
    assert calls == [("set_value", {"entity_id": "number.hx9_sp", "value": 150.0}, "u1")]
    assert inv.audit[-1]["action"] == "write number.hx9_sp: 140 → 150"
    hass.states.async_set(
        "number.hx9_high_supply_temperature_limit", "200", {"min": 150, "max": 250}
    )
    with pytest.raises(control.WriteRefused):
        await control.write(
            hass,
            inv,
            "hx_9",
            "number.hx9_high_supply_temperature_limit",
            "set",
            240,
            {"name": "Admin"},
        )
    with pytest.raises(control.WriteRefused):
        await control.write(
            hass, inv, "hx_9", "switch.other_equipment", "on", None, {"name": "Admin"}
        )
    inv.locked = frozenset({"hx_9"})
    with pytest.raises(control.WriteRefused):
        await control.write(hass, inv, "hx_9", "number.hx9_sp", "set", 150, {"name": "Admin"})
    assert len(calls) == 1


def test_dashboard_toggle_confirms_old_to_new_and_uses_the_guarded_service():
    rec = record()
    operate = {i["entity_id"]: i for i in control.writable_points(rec, HX, STATES)}
    drawing = views.generic_drawing(rec, HX)
    elements = views.overlay(drawing, views.bindings_of(rec, HX), operate, "hx_9")
    taps = [
        e["elements"][0]["tap_action"]
        for e in elements
        if e["type"] == "conditional"
        and e["elements"][0]["type"] == "state-label"
        and e["elements"][0]["tap_action"]["action"] == "perform-action"
    ]
    assert [t["confirmation"]["text"] for t in taps] == [
        "Pump A command: on → off?",
        "Pump A command: off → on?",
    ]
    assert {t["perform_action"] for t in taps} == {"bms_equipment_builder.write"}
    navs = [e for e in elements if e.get("tap_action", {}).get("action") == "navigate"]
    assert [n["entity"] for n in navs] == ["number.hx9_sp"]
    assert (
        navs[0]["tap_action"]["navigation_path"]
        == "/bms-equipment-builder?operate=hx_9&entity=number.hx9_sp"
    )
    text = json.dumps(elements)
    assert "switch.hx9_high_temp_trip" in text  # shown
    assert 'high_temp_trip", "command"' not in text  # never commanded


# ---- entity editing with propagation -----------------------------------------------------


class Board:
    def __init__(self, config):
        self.config = config
        self.saved = None

    async def async_save(self, config):
        self.saved = config


async def test_rename_carries_the_new_id_everywhere(hass, hass_storage, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "packages").mkdir()
    (tmp_path / "automations.yaml").write_text(
        "- trigger: {entity_id: number.hx9_sp}\n  x: number.hx9_sp_2\n"
    )
    (tmp_path / "packages" / "hx.yaml").write_text("sensor: number.hx9_sp\n")
    (tmp_path / "scripts.yaml").write_text("nothing: here\n")
    registry = er.async_get(hass)
    registry.async_get_or_create("number", "demo", "sp1", suggested_object_id="hx9_sp")
    inv = Inventory(hass, CATALOG)
    inv.items = {"hx_9": record()}
    board = Board(
        {"views": [{"cards": [{"entity": "number.hx9_sp"}, {"entity": "number.hx9_sp_2"}]}]}
    )
    boards = {"lovelace": (board, board.config)}
    pre = await rename.preview(hass, inv, boards, "number.hx9_sp", "number.hx9_supply_sp")
    assert pre["records"] == [{"id": "hx_9", "name": "HX-9", "count": 1}]
    assert pre["dashboards"] == [{"url_path": "lovelace", "count": 1}]
    assert sorted(f["path"] for f in pre["files"]) == ["automations.yaml", "packages/hx.yaml"]
    reloads = []
    for domain in ("automation", "script", "template"):
        hass.services.async_register(domain, "reload", lambda call: reloads.append(call.domain))
    result = await rename.apply(
        hass, inv, boards, "number.hx9_sp", "number.hx9_supply_sp", user="Admin"
    )
    assert registry.async_get("number.hx9_supply_sp") is not None
    assert inv.items["hx_9"]["bindings"]["WATER_SP"]["entity_id"] == "number.hx9_supply_sp"
    assert inv.items["hx_9"]["revision"] == 2
    assert board.saved["views"][0]["cards"] == [
        {"entity": "number.hx9_supply_sp"},
        {"entity": "number.hx9_sp_2"},
    ]
    text = (tmp_path / "automations.yaml").read_text()
    assert "number.hx9_supply_sp}" in text and "number.hx9_sp_2" in text
    backups = list(tmp_path.glob("automations.yaml.bms-*.bak"))
    assert backups and "number.hx9_sp}" in backups[0].read_text()
    assert result["restart_recommended"] is True
    assert set(result["reloaded"]) == {"automation", "script", "template"}


async def test_rename_is_refused_for_unknown_or_taken_ids(hass):
    registry = er.async_get(hass)
    registry.async_get_or_create("number", "demo", "a", suggested_object_id="a1")
    registry.async_get_or_create("number", "demo", "b", suggested_object_id="b1")
    inv = Inventory(hass, CATALOG)
    with pytest.raises(ValueError, match="no unique ID"):
        await rename.preview(hass, inv, {}, "number.yaml_only", "number.x")
    with pytest.raises(ValueError, match="already exists"):
        await rename.preview(hass, inv, {}, "number.a1", "number.b1")
    with pytest.raises(ValueError, match="keep the domain"):
        await rename.preview(hass, inv, {}, "number.a1", "switch.a1")
