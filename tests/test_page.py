"""1.19.0: the machine page laid out like a hand-made operator view (synthetic names only)."""

import asyncio
import json
import re
from types import SimpleNamespace

from custom_components.bms_equipment_builder import dashboard_style, extras, isometric, page, views
from custom_components.bms_equipment_builder.catalog import load_catalog

T = {t["id"]: t for t in load_catalog()["templates"]}
U = "unit_7"
MONITOR = [
    (f"sensor.{U}_supply_temp", "UNIT-7 Supply Temp", "point", "°F"),
    (f"sensor.{U}_return_temp", "UNIT-7 Return Temp", "point", "°F"),
    ("sensor.outdoor_temp_site", "Outdoor_Temp_Site", "point", "°F"),
    (f"sensor.{U}_delta_t", "UNIT-7 Delta T", "point", "°F"),
    (f"sensor.{U}_calc_supply_sp", "UNIT-7 Calc Supply SP", "point", "°F"),
    (f"switch.{U}_enable", "UNIT-7 Enable", "point", None),
    (f"switch.{U}_outdoor_reset_enable", "UNIT-7 Outdoor Reset Enable", "point", None),
    (f"switch.{U}_steam_valve_manual_mode", "UNIT-7 Steam Valve Manual Mode", "point", None),
    (f"switch.{U}_outdoor_heating_enable", "UNIT-7 Outdoor Heating Enable", "point", None),
    (f"switch.{U}_auto_alternate_lead_pump", "UNIT-7 Auto Alternate Lead Pump", "point", None),
    (f"number.{U}_manual_supply_setpoint", "UNIT-7 Manual Supply Setpoint", "setting", "°F"),
    (f"number.{U}_manual_steam_valve", "UNIT-7 Manual Steam Valve", "setting", "%"),
    (f"number.{U}_lead_pump", "UNIT-7 Lead Pump", "setting", None),
    (f"number.{U}_minimum_supply_setpoint", "UNIT-7 Minimum Supply Setpoint", "setting", "°F"),
    (f"number.{U}_maximum_supply_setpoint", "UNIT-7 Maximum Supply Setpoint", "setting", "°F"),
    (f"number.{U}_oat_reset_low", "UNIT-7 OAT Reset Low", "setting", "°F"),
    (f"number.{U}_oat_reset_high", "UNIT-7 OAT Reset High", "setting", "°F"),
    (f"number.{U}_steam_valve_kp", "UNIT-7 Steam Valve Kp", "setting", None),
    (f"number.{U}_steam_valve_rate_limit", "UNIT-7 Steam Valve Rate Limit", "setting", "%/s"),
    (f"number.{U}_pump_postrun", "UNIT-7 Pump Postrun", "setting", "s"),
    (f"number.{U}_oat_heating_enable", "UNIT-7 OAT Heating Enable", "setting", "°F"),
    (f"number.{U}_steam_valve_trip", "UNIT-7 Steam Valve Trip", "setting", "°F"),
    (f"number.{U}_ct_proof_amps", "UNIT-7 CT Proof Amps", "setting", "A"),
    (f"number.{U}_high_pressure_alarm", "UNIT-7 High Pressure Alarm", "alarm", "psi"),
    (f"sensor.{U}_min_supply_sp", "UNIT-7 Min Supply SP", "point", "°F"),
    (f"sensor.{U}_steam_valve", "UNIT-7 Steam Valve", "point", "%"),
    (f"sensor.{U}_active_pump", "UNIT-7 Active Pump", "point", None),
    (f"sensor.{U}_supply_pressure", "UNIT-7 Supply Pressure", "point", "psi"),
    (f"sensor.{U}_oat_watchdog", "UNIT-7 OAT Watchdog", "point", "s"),
    (f"sensor.{U}_supply_press_volts", "UNIT-7 Supply Press Input", "point", "V"),
    (f"sensor.{U}_status", "UNIT-7 Status", "status", None),
    (f"binary_sensor.{U}_running", "UNIT-7 Running", "status", None),
    (f"binary_sensor.{U}_pump_1_running", "UNIT-7 Pump 1 Running", "status", None),
    (f"binary_sensor.{U}_modbus_offline", "UNIT-7 Modbus Offline", "point", None),
    (f"binary_sensor.{U}_supply_sensor_fail", "UNIT-7 Supply Sensor Fail", "point", None),
    (f"binary_sensor.{U}_high_supply_temp", "UNIT-7 High Supply Temp", "point", None),
    (f"binary_sensor.{U}_general_alarm", "UNIT-7 General Alarm", "alarm", None),
    (f"button.{U}_reset_alarms", "UNIT-7 Reset Alarms", "action", None),
]
BIND = {
    "SWT": f"sensor.{U}_supply_temp",
    "RWT": f"sensor.{U}_return_temp",
    "WATER_SP": f"sensor.{U}_calc_supply_sp",
    "VALVE_CMD": f"sensor.{U}_steam_valve",
    "PUMP_A_PROOF": f"binary_sensor.{U}_pump_1_running",
    "LEAD": f"number.{U}_lead_pump",
    "OAT": "sensor.outdoor_temp_site",
}
RECORD = {
    "id": U,
    "name": "UNIT-7",
    "template_id": "hx_steam",
    "dashboard_url": "/lovelace/unit7",
    "monitor_entities": [{"entity_id": e, "label": n, "category": c} for e, n, c, _u in MONITOR],
    "bindings": {k: {"entity_id": v} for k, v in BIND.items()},
}
INFO = {e: {"unit": u, "device_class": None, "name": n} for e, n, _c, u in MONITOR}
TEMPLATE = T["hx_steam"]
DRAWING = views.generic_drawing(RECORD, TEMPLATE)


def model(writable=True):
    s = extras.classify(RECORD, set(BIND.values()), INFO)
    return page.page_model(
        RECORD, TEMPLATE, DRAWING, s, INFO, writable, views.bindings_of(RECORD, TEMPLATE)
    )


def view(style, operable=True, locked=False, grafana=None):
    s = extras.classify(RECORD, set(BIND.values()), INFO)
    return views.machine_view(
        RECORD,
        TEMPLATE,
        DRAWING,
        sections=s,
        info=INFO,
        operable=operable,
        locked=locked,
        grafana_panel=grafana,
        style=style,
    )


def test_operator_controls_start_with_system_enable_then_by_purpose():
    labels = [c["label"] for c in model()["controls"]]
    assert labels[0] == "System enable"
    assert labels.index("Manual Supply Setpoint") < labels.index("Lead Pump")
    assert labels.index("Lead Pump") < labels.index("Steam Valve Manual Mode")
    assert "Steam Valve Trip" not in labels  # protected


def test_engineering_groups_named_like_an_operator_view():
    groups = {g["title"]: g["items"] for g in model()["groups"]}
    assert list(groups)[:4] == [
        "Supply setpoint",
        "Steam valve control",
        "Pump rotation",
        "Heating enable and limits",
    ]
    assert "Sensor diagnostics" in groups and "Transducers & CTs" in groups

    def labels(title):
        return [i["label"] for i in groups[title]]

    assert "Steam Valve Rate Limit" in labels("Steam valve control")  # a rate, not a limit
    assert {"Steam Valve Trip", "OAT Heating Enable"} <= set(labels("Heating enable and limits"))
    assert {"CT Proof Amps", "High Pressure Alarm"} <= set(labels("Transducers & CTs"))
    protected = {i["label"] for items in groups.values() for i in items if i["protected"]}
    assert {"Steam Valve Trip", "High Pressure Alarm", "Calc Supply SP"} <= protected
    assert "Manual Supply Setpoint" not in protected


def test_process_lists_trends_and_banner():
    m = model()
    lists = dict(m["lists"])
    assert list(lists) == ["Process", "Pumps", "Outdoor reset / OAT link"]
    names = {label for items in lists.values() for _e, label in items}
    assert "Min Supply SP" not in names  # a readback of an adjustable value
    assert "Outdoor air temperature" in [label for _e, label in lists["Outdoor reset / OAT link"]]
    trends = dict(m["trends"])
    assert list(trends) == ["Temperature", "Steam valve demand", "Pumps", "Pressure"]
    assert [e for e, _ in trends["Steam valve demand"]] == [
        f"sensor.{U}_steam_valve",
        f"number.{U}_manual_steam_valve",
    ]
    assert [c[0] for c in m["chips"]] == [
        "System",
        "Running",
        "Heating Enable",
        "Setpoint",
        "Steam Valve",
        "Lead Pump",
    ]
    assert m["offline"] == f"binary_sensor.{U}_modbus_offline"
    assert m["general"] == [f"binary_sensor.{U}_general_alarm"]
    assert [k["label"] for k in m["kpis"]][:3] == [
        "Supply Temp",
        "Return Temp",
        "Outdoor air temperature",
    ]
    assert m["curve"]["oc"] == f"number.{U}_oat_reset_low"
    assert m["curve"]["on"] == f"number.{U}_oat_heating_enable"  # the number, not the switch


def cards(v):
    out = []

    def walk(c):
        out.append(c)
        for x in c.get("cards") or []:
            walk(x)

    for c in v["cards"]:
        walk(c)
    return out


def test_enhanced_page_matches_the_operator_layout():
    v = view("enhanced", grafana="grafana_app")
    assert v["background"] == page.BG
    top = v["cards"][0]["cards"]
    assert top[0]["type"] == "horizontal-stack" and top[2]["type"] == isometric.SWITCH
    assert [c["type"] for c in top[2]["cards"]] == ["picture-elements", isometric.HX]
    headers = [c["name"] for c in top if c.get("type") == "custom:button-card" and "label" in c]
    assert headers == [
        "Operator controls",
        "Process & pumps",
        "24-hour trends",
        "Engineering adjustments",
        "Alarms",
        "Configuration",
    ]
    text = json.dumps(v)
    assert "'set_value'" in text and "button.press" in text
    assert "'grafana_app'" not in text and '\\"grafana_app\\"' in text  # JSON-quoted in JS
    assert "Outdoor air reset curve" in text
    # Editable rows are tinted with their group colour; read-only rows are a plain panel.
    rows = [c for c in cards(v) if c.get("type") == "tile"]
    trip = next(r for r in rows if r["entity"] == f"number.{U}_steam_valve_trip")
    kp = next(r for r in rows if r["entity"] == f"number.{U}_steam_valve_kp")
    assert "features" not in trip and "#f59e0b" not in trip["card_mod"]["style"]
    assert kp["features"][0]["style"] == "buttons" and "#f59e0b" in kp["card_mod"]["style"]


def test_enhanced_page_is_read_only_unless_operable_and_never_for_locked():
    for v in (view("enhanced", operable=False), view("enhanced", locked=True)):
        text = json.dumps(v)
        for word in ("set_value", "button.press", '"toggle"', "numeric-input", "confirmation"):
            assert word not in text, word
    assert "Locked" in json.dumps(view("enhanced", locked=True))


def test_banner_script_escapes_names_and_watches_its_entities():
    rec = {**RECORD, "name": "<b>X</b>"}
    s = extras.classify(rec, set(BIND.values()), INFO)
    v = views.machine_view(rec, TEMPLATE, DRAWING, sections=s, info=INFO, style="enhanced")
    banner = v["cards"][0]["cards"][1]
    script = banner["custom_fields"]["head"]
    assert "const esc" in script and "${esc(B.title)}" in script
    assert f"binary_sensor.{U}_modbus_offline" in banner["triggers_update"]
    assert f"sensor.{U}_supply_temp" in banner["triggers_update"]


def test_grids_never_leave_empty_cells():
    assert page._even_columns(4, 4) == 4 and page._even_columns(4, 2) == 2
    assert page._even_columns(3, 2) is None and page._even_columns(1, 4) == 1
    css = page._grid([{}] * 5, 300)["card_mod"]["style"]
    assert "flex-wrap: wrap" in css and re.search(r"flex: 1 1 300px", css)


def test_lists_and_adjustments_fill_full_rows():
    # 1.20.5: Process & pumps is ONE card and Engineering adjustments ONE grid; each group
    # starts on a full-width label and its items fill complete rows (no stretched or uneven
    # per-group boxes leaving empty space).
    s = extras.classify(RECORD, set(BIND.values()), INFO)
    v = views.machine_view(RECORD, TEMPLATE, DRAWING, sections=s, info=INFO, style="enhanced")
    cards = v["cards"][0]["cards"]
    names = [c.get("name") for c in cards]
    proc = cards[names.index("Process & pumps") + 1]
    assert proc["type"] == "entities"
    assert "grid-template-columns: repeat(auto-fill" in proc["card_mod"]["style"]
    assert [r["type"] for r in proc["entities"] if "type" in r][0] == "section"
    eng = cards[names.index("Engineering adjustments") + 1]
    css = eng["card_mod"]["style"]
    assert "repeat(auto-fill" in css and "grid-column: 1 / -1" in css
    assert "grid-auto-flow: row dense" in css
    for block in eng["cards"]:
        assert block["type"] == "grid" and block["cards"][0]["type"] == "custom:button-card"
        assert all(c["type"] == "tile" for c in block["cards"][1:])
        small = len(block["cards"]) <= 3
        i = eng["cards"].index(block) + 1
        assert (f":nth-child({i})" in css) == small


def test_short_name_drops_controller_and_equipment_prefix():
    assert extras.short_name("T3BB HX302 KP", "HX-302") == "KP"
    assert extras.short_name("DA HX-404 Supply Water Temp", "HX-404") == "Supply Water Temp"
    assert extras.short_name("HX302-007 Supply Sensor Failure", "HX-302") == (
        "HX302-007 Supply Sensor Failure"
    )
    assert extras.short_name("T3BB HX Rate Limit", "HX-302") == "T3BB HX Rate Limit"
    assert extras.short_name("T3BB HX302", "HX-302") == "T3BB HX302"


def fake_hass(urls):
    items = [{"url": u, "type": "module"} for u in urls]
    resources = SimpleNamespace(loaded=True, async_items=lambda: items)
    return SimpleNamespace(data={"lovelace": SimpleNamespace(resources=resources)})


def test_style_follows_the_installed_cards_unless_chosen():
    both = fake_hass(["/local/community/button-card/button-card.js", "/hacsfiles/card-mod.js"])
    one = fake_hass(["/local/community/button-card/button-card.js"])
    run = asyncio.run
    assert run(dashboard_style(both, {})) == "enhanced"
    assert run(dashboard_style(one, {})) == "native"
    assert run(dashboard_style(both, {"dashboard_style": "native"})) == "native"
    assert run(dashboard_style(SimpleNamespace(data={}), {})) == "native"


def test_enhanced_page_reuses_the_machines_own_floorplan_card():
    floorplan = {
        "type": "custom:floorplan-card",
        "config": {
            "image": "/local/floorplan/unit7.svg",
            "rules": [{"element": "pipe_1", "entities": [BIND["SWT"], BIND["RWT"]]}],
        },
        "card_mod": {"style": "ha-card { padding: 0; }"},
    }
    sources = views.view_sources({"lovelace": {"views": [{"path": "unit7", "cards": [floorplan]}]}})
    assert sources[0]["card"] == floorplan and sources[0]["card"] is not floorplan
    source = {"link": "/lovelace/unit7", "title": "UNIT-7"}
    drawing = {**DRAWING, "floorplan_card": sources[0]["card"]}
    s = extras.classify(RECORD, set(BIND.values()), INFO)
    enhanced = views.machine_view(
        RECORD, TEMPLATE, drawing, source, sections=s, info=INFO, style="enhanced"
    )
    assert enhanced["cards"][0]["cards"][2]["cards"][0] == floorplan  # its own styling kept
    native = views.machine_view(
        RECORD, TEMPLATE, drawing, source, sections=s, info=INFO, style="native"
    )
    assert "custom:floorplan-card" not in json.dumps(native)  # core cards only


def test_enhanced_system_overview_and_member_pages():
    from custom_components.bms_equipment_builder.systems import clean_system

    catalog = load_catalog()
    ahu = {
        "id": "ahu_7",
        "name": "AHU-7",
        "template_id": "ahu_economizer",
        "bindings": {"SAT": {"entity_id": "sensor.ahu_7_sat"}},
    }
    items = {U: RECORD, "ahu_7": ahu}
    raw = {
        "id": "loop_7",
        "name": "Loop 7",
        "members": [U, "ahu_7"],
        "connections": [
            {
                "from": {"equipment": U, "port": "secondary_supply_out"},
                "to": {"equipment": "ahu_7", "port": "heating_coil_supply_in"},
                "medium": "hot_water",
                "confirmed": True,
            }
        ],
    }
    system = clean_system(raw, items, catalog)
    members = [(items[e], T[items[e]["template_id"]]) for e in system["members"]]
    drawings = {r["id"]: (views.generic_drawing(r, t), None) for r, t in members}
    s = extras.classify(RECORD, set(BIND.values()), INFO)
    page_hx = views.machine_view(
        RECORD,
        TEMPLATE,
        DRAWING,
        sections=s,
        info=INFO,
        style="enhanced",
        system=("Loop 7", "/bms-sys-loop-7/system"),
    )
    config = views.system_config(
        system,
        members,
        drawings,
        {U: f"sensor.{U}_health"},
        "bms-sys-loop-7",
        pages={U: page_hx},
        style="enhanced",
        problems={U: f"binary_sensor.{U}_problem"},
    )
    overview, hx_tab, ahu_tab = config["views"]
    cards = overview["cards"][0]["cards"]
    names = [b["name"] for b in cards[0]["cards"]]
    assert names == ["Home", "Loop 7", "UNIT-7", "AHU-7"]
    banner = cards[1]
    assert f"binary_sensor.{U}_problem" in banner["triggers_update"]
    assert f"sensor.{U}_health" in banner["triggers_update"]
    assert "equipment with findings" in banner["custom_fields"]["head"]
    assert cards[2]["type"] == "picture-elements"
    assert hx_tab["path"] == U and hx_tab["cards"] == page_hx["cards"]
    assert [b["name"] for b in hx_tab["cards"][0]["cards"][0]["cards"]][:2] == ["Back", "Loop 7"]
    assert ahu_tab["path"] == "ahu_7"  # no page given: the simple monitoring view


def test_number_control_is_one_card_with_steppers_and_back_button():
    from custom_components.bms_equipment_builder import page

    card, wide = page.control_card(
        {"entity": "number.unit_sp", "label": "Manual Supply Setpoint", "group": "setpoint"}, True
    )
    assert wide and card["type"] == "custom:button-card"
    assert "card_mod" not in card and card["show_icon"] is False
    assert set(card["custom_fields"]) == {"minus", "plus"}
    minus, plus = card["custom_fields"]["minus"], card["custom_fields"]["plus"]
    # The buttons are HTML with a click handler rendered by the control card itself:
    # a nested card's [[[ ]]] action would be evaluated by the parent on every render.
    assert isinstance(minus, str) and "@click=${go}" in minus and "mdi:minus" in minus
    assert "sign = -1;" in minus and "sign = 1;" in plus and "mdi:plus" in plus
    # One debounced write from the accumulated target, never one write per press.
    assert "'set_value'" in minus and "clearTimeout(p.h)" in minus and "}, 1200);" in minus
    assert "pointer-events: auto" in minus and card["tap_action"] == {"action": "none"}
    # A slow controller (Modbus write + read-back up to ~20 s) keeps the pending value.
    assert "< 45000" in minus and "e.t = Date.now(); ref(); setTimeout(ref, 45500)" in minus
    assert "> 45000" in card["state_display"]
    # The pending target is shown dimmed in the card until the entity reports it.
    assert "__bmsStep" in card["state_display"] and "\u2026" in card["state_display"]
    assert any("opacity" in d for d in card["styles"]["state"])
    areas = [d for d in card["styles"]["grid"] if "grid-template-areas" in d][0]
    assert areas["grid-template-areas"] == '"minus n plus" "minus s plus"'

    nav = page.nav_row({"name": "UNIT", "dashboard_url": ""}, None)
    back = nav["cards"][0] if isinstance(nav, dict) else nav[0]
    assert back["name"] == "Back" and back["tap_action"]["action"] == "javascript"


def test_reset_curve_for_helpers_named_reset_oat_low_and_reset_sp_max():
    """1.20.6: helpers named "Reset OAT Low" / "Reset SP Max" and a number setpoint."""
    u = "unit_9"
    mon = [
        (f"sensor.{u}_supply_temperature", "UNIT-9 Supply Temperature", "point", "°F"),
        (f"sensor.{u}_return_temperature", "UNIT-9 Return Temperature", "point", "°F"),
        ("sensor.outdoor_air_site", "Outdoor Air Site", "point", "°F"),
        (f"number.{u}_supply_setpoint", "UNIT-9 Supply Setpoint", "setting", "°F"),
        (f"input_boolean.{u}_oat_reset_enable", "UNIT-9 OAT Reset Enable", "point", None),
        (f"input_number.{u}_reset_sp_max", "UNIT-9 Reset SP Max", "setting", "°F"),
        (f"input_number.{u}_reset_sp_min", "UNIT-9 Reset SP Min", "setting", "°F"),
        (f"input_number.{u}_reset_oat_low", "UNIT-9 Reset OAT Low", "setting", "°F"),
        (f"input_number.{u}_reset_oat_high", "UNIT-9 Reset OAT High", "setting", "°F"),
        (f"number.{u}_valve_high_threshold", "UNIT-9 Valve High Threshold", "setting", "%"),
        (f"number.{u}_oat_on", "UNIT-9 OAT ON", "setting", "°F"),
        (f"number.{u}_oat_off", "UNIT-9 OAT OFF", "setting", "°F"),
    ]
    bind = {
        "SWT": f"sensor.{u}_supply_temperature",
        "RWT": f"sensor.{u}_return_temperature",
        "WATER_SP": f"number.{u}_supply_setpoint",
        "OAT": "sensor.outdoor_air_site",
    }
    record = {
        "id": u,
        "name": "UNIT-9",
        "template_id": "hx_leadlag",
        "monitor_entities": [{"entity_id": e, "label": n, "category": c} for e, n, c, _ in mon],
        "bindings": {k: {"entity_id": v} for k, v in bind.items()},
    }
    info = {e: {"unit": un, "device_class": None, "name": n} for e, n, _c, un in mon}
    template = T["hx_leadlag"]
    s = extras.classify(record, set(bind.values()), info)
    m = page.page_model(
        record,
        template,
        views.generic_drawing(record, template),
        s,
        info,
        True,
        views.bindings_of(record, template),
    )
    assert m["curve"] is not None
    assert m["curve"]["oc"] == f"input_number.{u}_reset_oat_low"
    assert m["curve"]["ow"] == f"input_number.{u}_reset_oat_high"
    assert m["curve"]["sc"] == f"input_number.{u}_reset_sp_max"
    assert m["curve"]["sw"] == f"input_number.{u}_reset_sp_min"
    assert m["curve"]["sp"] == f"number.{u}_supply_setpoint"
    assert m["curve"]["oat"] == "sensor.outdoor_air_site"
    assert m["curve"]["autoE"] == f"input_boolean.{u}_oat_reset_enable"
    assert m["curve"]["on"] == f"number.{u}_oat_on"
    assert m["curve"]["off"] == f"number.{u}_oat_off"
