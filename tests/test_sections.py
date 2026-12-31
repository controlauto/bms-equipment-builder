"""1.16.0: dashboards built from the curated monitor entities (synthetic names only)."""

import json

from screens import desktop_tiles

from custom_components.bms_equipment_builder import extras, isometric, views
from custom_components.bms_equipment_builder.catalog import load_catalog

T = {t["id"]: t for t in load_catalog()["templates"]}

MONITOR = [
    ("sensor.unit_9_supply_temp", "UNIT-9 Supply Temp", "point"),
    ("sensor.unit_9_delta_t", "UNIT-9 Delta T", "point"),
    ("sensor.unit_9_supply_press_volts", "UNIT-9 Supply Press Input", "point"),
    ("switch.unit_9_enable", "UNIT-9 Enable", "point"),
    ("binary_sensor.unit_9_high_supply_temp", "UNIT-9 High Supply Temp", "point"),
    ("binary_sensor.unit_9_pump_1_running", "UNIT-9 Pump 1 Running", "status"),
    ("sensor.unit_9_status", "UNIT-9 Status", "status"),
    ("number.unit_9_manual_supply_setpoint", "UNIT-9 Manual Supply Setpoint", "setting"),
    ("number.unit_9_minimum_supply_setpoint", "UNIT-9 Minimum Supply Setpoint", "setting"),
    ("number.unit_9_valve_kp", "UNIT-9 Valve Kp", "setting"),
    ("number.unit_9_valve_rate_limit", "UNIT-9 Valve Rate Limit", "setting"),
    (
        "number.unit_9_high_supply_temperature_limit",
        "UNIT-9 High Supply Temperature Limit",
        "setting",
    ),
    ("number.unit_9_valve_trip", "UNIT-9 Valve Trip", "setting"),
    ("number.unit_9_high_pressure_alarm", "UNIT-9 High Pressure Alarm", "alarm"),
    ("binary_sensor.unit_9_general_alarm", "UNIT-9 General Alarm", "alarm"),
    ("sensor.unit_9_gone", "UNIT-9 Missing", "point"),
]
RECORD = {
    "id": "unit_9",
    "name": "UNIT-9",
    "template_id": "hx_steam",
    "bindings": {"SWT": {"entity_id": "sensor.unit_9_supply_temp"}},
    "monitor_entities": [{"entity_id": e, "label": n, "category": c} for e, n, c in MONITOR],
}
INFO = {
    e: {
        "unit": "°F" if "temp" in e and e.startswith("sensor") else None,
        "device_class": None,
        "name": n,
    }
    for e, n, _c in MONITOR
    if e != "sensor.unit_9_gone"
}
INFO["button.unit_9_reset_alarms"] = {
    "unit": None,
    "device_class": None,
    "name": "UNIT-9 Reset Alarms",
}


def sections():
    record = {
        **RECORD,
        "monitor_entities": RECORD["monitor_entities"]
        + [
            {
                "entity_id": "button.unit_9_reset_alarms",
                "label": "UNIT-9 Reset Alarms",
                "category": "action",
            }
        ],
    }
    return extras.classify(record, {"sensor.unit_9_supply_temp"}, INFO)


def labels(items):
    return [label for _e, label in items]


def test_classification_by_what_entities_are():
    s = sections()
    assert labels(s["controls"]) == ["Enable", "Manual Supply Setpoint"]
    assert s["settings"]["Setpoints & reset"] == [
        ("number.unit_9_minimum_supply_setpoint", "Minimum Supply Setpoint")
    ]
    assert labels(s["settings"]["Valve & PID"]) == [
        "Valve Kp",
        "Valve Rate Limit",
    ]  # rate limit is tuning
    assert labels(s["protected"]) == [
        "High Supply Temperature Limit",
        "Valve Trip",
        "High Pressure Alarm",
    ]
    assert labels(s["alarms"]) == ["High Supply Temp", "General Alarm"]
    assert labels(s["status"]) == ["Pump 1 Running", "Status"]
    assert labels(s["process"]) == ["Delta T"]  # the mapped supply temp is not repeated
    assert labels(s["diagnostics"]) == ["Supply Press Input"]
    assert labels(s["actions"]) == ["Reset Alarms"]
    assert "Missing" not in json.dumps(s)  # entities that do not exist are left out


def test_prefix_finds_the_equipment_family_only():
    ids = [e for e, _n, _c in MONITOR] + ["sensor.oat_outdoor"]
    assert extras.entity_prefix(ids) == "unit_9_"
    assert extras.entity_prefix(["sensor.a_1", "sensor.b_2", "sensor.c_3"]) is None


def drawing():
    return views.generic_drawing(RECORD, T["hx_steam"])


def test_settings_are_read_only_unless_operable_and_protected_always():
    s = sections()
    ro = json.dumps(
        views.settings_cards(RECORD, T["hx_steam"], drawing(), False, s, operable=False)
    )
    assert "numeric-input" not in ro and '"toggle"' not in ro and "Read only" in ro
    cards = views.settings_cards(RECORD, T["hx_steam"], drawing(), False, s, operable=True)
    tiles = {t["entity"]: t for t in desktop_tiles(cards)}
    assert tiles["number.unit_9_manual_supply_setpoint"]["features"][0]["style"] == "buttons"
    assert tiles["switch.unit_9_enable"]["features"] == [{"type": "toggle"}]
    for protected in ("number.unit_9_valve_trip", "number.unit_9_high_supply_temperature_limit"):
        assert "features" not in tiles[protected]
    locked = json.dumps(
        views.settings_cards(RECORD, T["hx_steam"], drawing(), True, s, operable=True)
    )
    assert "numeric-input" not in locked and "Locked" in locked


def test_alarms_tab_history_and_resets_only_when_operable():
    s = sections()
    ro = views.alarms_view(RECORD, s, operable=False)
    text = json.dumps(ro)
    assert "button.press" not in text and "Alarm history" in text and '"entity-filter"' in text
    op = json.dumps(views.alarms_view(RECORD, s, operable=True))
    assert "button.press" in op and "confirmation" in op


def test_monitoring_adds_status_process_and_active_alarms_without_controls():
    s = sections()
    view = views.equipment_view(RECORD, T["hx_steam"], drawing(), sections=s)
    text = json.dumps(view)
    assert "Status" in text and "More process values" in text and "Active alarms" in text
    for word in ("toggle", "numeric-input", "perform-action", "button.press"):
        assert word not in text
    assert "switch.unit_9_enable" not in text  # controls live in Settings, not Monitoring


def test_trends_grouped_by_unit_with_grafana_link():
    s = sections()
    view = views.trends_view(RECORD, T["hx_steam"], s, INFO, "grafana_app")
    graphs = [c for c in view["cards"][0]["cards"] if c["type"] == "history-graph"]
    assert (
        graphs[0]["title"] == "Temperatures"
        and "sensor.unit_9_supply_temp" in graphs[0]["entities"]
    )
    head = view["cards"][0]["cards"][0]["content"]
    assert "[Open Grafana](/grafana_app)" in head and "bms-unit-9" in head
    plain = views.trends_view(RECORD, T["hx_steam"], s, INFO)["cards"][0]["cards"][0]["content"]
    assert "Grafana" not in plain


def test_controls_already_mapped_as_points_are_not_repeated():
    record = {
        **RECORD,
        "bindings": {"WATER_SP": {"entity_id": "number.unit_9_manual_supply_setpoint"}},
    }
    s = extras.classify(record, {"number.unit_9_manual_supply_setpoint"}, INFO)
    assert "number.unit_9_manual_supply_setpoint" not in json.dumps(s)


def walk(card):
    yield card
    for key in ("cards",):
        for c in card.get(key) or []:
            yield from walk(c)
    if isinstance(card.get("card"), dict):
        yield from walk(card["card"])


def all_cards(view):
    return [c for top in view["cards"] for c in walk(top)]


def headings(view):
    return [
        c["heading"]
        for c in view["cards"][0]["cards"]
        if c["type"] == "heading" and c.get("heading_style") == "title"
    ]


def test_one_page_per_machine_in_operator_order():
    s = sections()
    view = views.machine_view(RECORD, T["hx_steam"], drawing(), sections=s, info=INFO)
    assert view["path"] == "overview"
    assert headings(view) == [
        "Operator controls",
        "Process & pumps",
        "24-hour trends",
        "Engineering adjustments",
        "Alarms",
        "Configuration",
    ]
    types = [c["type"] for c in view["cards"][0]["cards"]]
    assert types[0] == "markdown"  # header with the live alarm pill and mode chips
    assert types.index(isometric.SWITCH) < types.index("entity-filter")


def tiles_of(view):
    return {c["entity"]: c for c in all_cards(view) if c.get("type") == "tile"}


def test_one_page_is_read_only_unless_operable():
    s = sections()
    ro = json.dumps(views.machine_view(RECORD, T["hx_steam"], drawing(), sections=s, info=INFO))
    for word in ("numeric-input", '"toggle"', "button.press", "perform-action"):
        assert word not in ro
    assert "Read only" in ro
    op = views.machine_view(
        RECORD,
        T["hx_steam"],
        drawing(),
        sections=s,
        info=INFO,
        operable=True,
        grafana_panel="g_app",
    )
    text = json.dumps(op)
    assert "numeric-input" in text and "button.press" in text and "[Open Grafana](/g_app)" in text
    tiles = tiles_of(op)
    for protected in ("number.unit_9_valve_trip", "number.unit_9_high_pressure_alarm"):
        assert "features" not in tiles[protected]
        assert tiles[protected]["color"] == "disabled"
    assert tiles["number.unit_9_valve_kp"]["features"][0]["type"] == "numeric-input"
    locked = json.dumps(
        views.machine_view(
            RECORD, T["hx_steam"], drawing(), sections=s, info=INFO, operable=True, locked=True
        )
    )
    assert "numeric-input" not in locked and "button.press" not in locked


def test_editable_fields_are_coloured_and_monitoring_is_neutral():
    s = sections()
    op = views.machine_view(RECORD, T["hx_steam"], drawing(), sections=s, info=INFO, operable=True)
    for tile in tiles_of(op).values():
        if tile.get("features") and tile["features"][0]["type"] != "trend-graph":
            assert tile["color"] not in ("disabled", "grey"), tile["entity"]
        elif "features" not in tile and tile["entity"].startswith(("number.", "switch.")):
            assert tile["color"] == "disabled", tile["entity"]


def test_readbacks_of_adjustable_values_are_not_repeated():
    record = {
        **RECORD,
        "monitor_entities": RECORD["monitor_entities"]
        + [{"entity_id": "sensor.unit_9_min_supply_sp", "label": "UNIT-9 Min Supply SP"}],
    }
    info = {**INFO, "sensor.unit_9_min_supply_sp": {"unit": "°F", "name": "x"}}
    s = extras.classify(record, {"sensor.unit_9_supply_temp"}, info)
    view = views.machine_view(record, T["hx_steam"], drawing(), sections=s, info=info)
    assert "sensor.unit_9_min_supply_sp" not in json.dumps(view)
    assert "number.unit_9_minimum_supply_setpoint" in json.dumps(view)


def test_original_view_link_option_hides_the_button(monkeypatch):
    import custom_components.bms_equipment_builder as integ

    record = dict(RECORD, dashboard_url="/lovelace/unit_9")
    monkeypatch.setattr(integ, "equipment_sections", lambda hass, rec, tpl: (INFO, sections()))

    class Inv:
        options = {"dashboard_style": "enhanced"}

    shown = json.dumps(
        integ.machine_page(None, Inv, record, T["hx_steam"], drawing(), None, "enhanced")
    )
    assert "/lovelace/unit_9" in shown
    Inv.options = {"original_view_link": False}
    hidden = json.dumps(
        integ.machine_page(None, Inv, record, T["hx_steam"], drawing(), None, "enhanced")
    )
    assert "/lovelace/unit_9" not in hidden and "Original view" not in hidden
    assert record["dashboard_url"] == "/lovelace/unit_9"  # the saved record is untouched
