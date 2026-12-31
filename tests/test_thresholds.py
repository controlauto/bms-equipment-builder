"""1.9.0: engineer-adjustable diagnostic thresholds (integration options)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bms_equipment_builder import DOMAIN
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.insights import (
    OPTIONS,
    analyze,
    analyze_history,
    history_tags,
    resolve_limits,
)
from custom_components.bms_equipment_builder.model import (
    clean_record,
    readiness,
    template_by_id,
)

CATALOG = load_catalog()
HX = template_by_id(CATALOG, "hx_leadlag")
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    return


def record(**tags):
    rec = {
        "id": "hx_9",
        "name": "HX-9",
        "template_id": "hx_leadlag",
        "bindings": {tag: {"entity_id": f"sensor.hx9_{tag.lower()}"} for tag in tags},
    }
    return clean_record(rec, CATALOG)


def live(value, changed=3 * 3600, age=5, unit=None):
    return {"state": str(value), "unit": unit, "age": age, "changed": changed}


def test_defaults_match_previous_constants():
    limits = resolve_limits()
    assert limits["stale_s"] == 3600
    assert limits["frozen_s"] == 12 * 3600
    assert limits["settle_s"] == 120
    assert limits["warmup_s"] == 1200
    assert limits["short_cycle_starts"] == 6
    assert limits["oscillation_window_s"] == 1800
    assert limits["hx_capacity_band"] == 10
    assert limits["hx_overheat_band"] == 15
    # every option resolves, with its default inside its own range
    assert all(low <= default <= high for default, low, high, _f, _n in OPTIONS.values())


def test_invalid_options_fall_back_to_defaults():
    limits = resolve_limits({"stale_minutes": 0, "frozen_hours": "x", "settle_minutes": 5})
    assert limits["stale_s"] == 3600
    assert limits["frozen_s"] == 12 * 3600
    assert limits["settle_s"] == 300


def test_capacity_and_overheat_bands_follow_options():
    rec = record(SWT=128, WATER_SP=137.5, VALVE_CMD=99, PUMP_A_PROOF="on")
    states = {
        "sensor.hx9_swt": live(128),
        "sensor.hx9_water_sp": live(137.5),
        "sensor.hx9_valve_cmd": live(99),
        "sensor.hx9_pump_a_proof": live("on"),
    }
    assert analyze(rec, HX, states) == []  # 9.5 °F below: inside the default 10 °F band
    tight = resolve_limits({"hx_capacity_band_f": 5})
    found = analyze(rec, HX, states, tight)
    assert [f["rule"] for f in found] == ["hx_capacity"]
    assert "20 min of flow" in found[0]["detail"]

    states["sensor.hx9_swt"] = live(150)
    states["sensor.hx9_valve_cmd"] = live(40)
    assert analyze(rec, HX, states) == []  # 12.5 °F above: inside the default 15 °F band
    found = analyze(rec, HX, states, resolve_limits({"hx_overheat_band_f": 10}))
    assert [f["rule"] for f in found] == ["hx_overheat"]


def test_settle_time_and_message_follow_options():
    rec = clean_record(
        {
            "id": "hx_9",
            "name": "HX-9",
            "template_id": "hx_leadlag",
            "bindings": {
                "PUMP_A_CMD": {"entity_id": "switch.hx9_pump_a"},
                "PUMP_A_PROOF": {"entity_id": "binary_sensor.hx9_pump_a"},
            },
        },
        CATALOG,
    )
    states = {
        "switch.hx9_pump_a": live("on", changed=200),
        "binary_sensor.hx9_pump_a": live("off", changed=200),
    }
    found = analyze(rec, HX, states)
    assert found[0]["rule"] == "command_without_proof"
    assert "over 2 min" in found[0]["detail"]
    assert analyze(rec, HX, states, resolve_limits({"settle_minutes": 5})) == []


def test_stale_threshold_follows_options():
    rec = record(SWT=140)
    states = {"sensor.hx9_swt": live(140, age=40 * 60, unit="°F")}
    default = readiness(rec, HX, set(states), states)
    assert default["health"]["stale"] == 0
    short = readiness(
        rec, HX, set(states), states, None, resolve_limits({"stale_minutes": 30})["stale_s"]
    )
    assert short["health"]["stale"] == 1


def test_history_window_and_counts_follow_options():
    rec = record(PUMP_A_PROOF="on", VALVE_CMD=50)
    limits = resolve_limits({"oscillation_window_minutes": 60, "short_cycle_starts": 3})
    assert history_tags(rec, HX, limits) == {"PUMP_A_PROOF": 3600, "VALVE_CMD": 3600}
    cycling = sorted(
        (NOW - m * 60, "on" if i % 2 else "off") for i, m in enumerate(range(50, 0, -8))
    )
    assert analyze_history(rec, HX, {"PUMP_A_PROOF": cycling}, NOW) == []
    found = analyze_history(rec, HX, {"PUMP_A_PROOF": cycling}, NOW, limits)
    assert [f["rule"] for f in found] == ["short_cycling"]
    hunting = sorted((NOW - (50 - i * 4) * 60, 30 if i % 2 else 70) for i in range(13))
    found = analyze_history(rec, HX, {"VALVE_CMD": hunting}, NOW, limits)
    assert [f["rule"] for f in found] == ["loop_oscillation"]
    assert "last 1 h" in found[0]["detail"]


async def test_options_flow_updates_thresholds(hass):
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
        inventory = hass.data[DOMAIN]["inventory"]
        assert inventory.limits["stale_s"] == 3600

        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.FORM
        assert set(result["data_schema"].schema) == set(OPTIONS) | {
            "settings_views",
            "locked_equipment",
            "grafana_panel",
            "original_view_link",
            "dashboard_style",
            "pid_views",
        }
        values = {key: default for key, (default, *_rest) in OPTIONS.items()}
        values["stale_minutes"] = 15
        values["settings_views"] = True
        values["locked_equipment"] = " hx_1, ahu_2 "
        values["grafana_panel"] = "/grafana_app/"
        values["dashboard_style"] = "enhanced"
        values["original_view_link"] = False
        result = await hass.config_entries.options.async_configure(result["flow_id"], values)
        await hass.async_block_till_done()
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options["stale_minutes"] == 15
        assert inventory.limits["stale_s"] == 900
        assert inventory.options["settings_views"] is True
        assert inventory.options["locked_equipment"] == "hx_1, ahu_2"
        assert inventory.options["grafana_panel"] == "grafana_app"
        assert inventory.options["dashboard_style"] == "enhanced"
        assert inventory.options["original_view_link"] is False
