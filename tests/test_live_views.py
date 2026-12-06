"""1.14.0: generated animations, live looks, Settings tab and Configuration page (synthetic)."""

import base64
import json

from custom_components.bms_equipment_builder import art, locked_equipment, pid, views
from custom_components.bms_equipment_builder.catalog import load_catalog

CATALOG = load_catalog()
T = {t["id"]: t for t in CATALOG["templates"]}


def rec(eid, template_id, **bindings):
    return {
        "id": eid,
        "name": eid.upper(),
        "template_id": template_id,
        "bindings": {tag: {"entity_id": e} for tag, e in bindings.items()},
    }


def decode(uri):
    return base64.b64decode(uri.split(",", 1)[1]).decode()


def test_rotors_turn_only_in_the_run_look():
    for kind in ("pump", "fan", "axial"):
        run = decode(art.symbol_overlay(kind, "run")["image"])
        idle = decode(art.symbol_overlay(kind, "fault")["image"])
        assert "animateTransform" in run, kind
        assert "animateTransform" not in idle, kind
    drawing = pid.render(rec("hx_1", "hx_steam"), T["hx_steam"])
    assert "animateTransform" not in drawing["svg"]  # the static drawing never claims running


def test_spill_damper_and_ahu_setpoints():
    tags = {p["tag"]: p for p in T["ahu_economizer"]["points"]}
    assert tags["EA_DAMPER"]["engineering_unit"] == "%"
    assert tags["SAT_SP"]["role"] == "setpoint" and tags["MIN_OA_SP"]["role"] == "setpoint"
    for t in CATALOG["templates"]:  # a spill damper wherever there is an outdoor air damper
        tags_t = {p["tag"] for p in t["points"]}
        assert ("EA_DAMPER" in tags_t) == ("OA_DAMPER" in tags_t), t["id"]
    r = rec("ahu_1", "ahu_economizer", EA_DAMPER="sensor.ahu_1_ea")
    drawing = pid.render(r, T["ahu_economizer"])
    assert ">EA damper<" in drawing["svg"] and drawing["anchors"]["EA_DAMPER"]["kind"] == "value"
    kinds = {(d["kind"], tuple(d["tags"])) for d in drawing["dynamics"]}
    assert ("damper", ("EA_DAMPER",)) in kinds and ("damper", ("OA_DAMPER",)) in kinds


def looks(r):
    t = T[r["template_id"]]
    drawing = views.generic_drawing(r, t)
    return views.dynamic_elements(drawing, views.bindings_of(r, t))


def test_live_looks_follow_mapped_points_only():
    assert looks(rec("ahu_1", "ahu_economizer")) == []
    r = rec(
        "ahu_1",
        "ahu_economizer",
        OA_DAMPER="sensor.ahu_1_oa",
        HTG_VALVE_CMD="sensor.ahu_1_hv",
        FREEZE_TRIP="binary_sensor.ahu_1_frz",
    )
    by_title = {}
    for e in looks(r):
        by_title.setdefault(e["elements"][0]["title"], []).append(e["conditions"])
    assert by_title["Damper partly open"] == [
        [{"condition": "numeric_state", "entity": "sensor.ahu_1_oa", "above": 10, "below": 60}]
    ]
    assert by_title["Damper open"][0][0]["above"] == 59.9
    assert {c[0]["entity"] for c in by_title["Valve modulating"]} == {"sensor.ahu_1_hv"}
    assert by_title["Coil active"] == [
        [{"condition": "numeric_state", "entity": "sensor.ahu_1_hv", "above": 1}]
    ]
    assert by_title["Trip"] == [
        [{"condition": "state", "entity": "binary_sensor.ahu_1_frz", "state": "on"}]
    ]


def test_hx_valve_look_prefers_position_feedback():
    r = rec("hx_1", "hx_steam", VALVE_CMD="sensor.hx_1_cmd", VALVE_FB="sensor.hx_1_fb")
    valve = [e for e in looks(r) if e["elements"][0]["title"].startswith("Valve")]
    assert {e["conditions"][0]["entity"] for e in valve} == {"sensor.hx_1_fb"}


def test_monitoring_view_has_compact_tiles_and_no_controls():
    r = rec(
        "hx_1",
        "hx_steam",
        SWT="sensor.hx_1_swt",
        WATER_SP="input_number.hx_1_sp",
        PUMP_A_CMD="input_boolean.hx_1_pa",
    )
    view = views.equipment_view(r, T["hx_steam"], views.generic_drawing(r, T["hx_steam"]))
    text = json.dumps(view)
    assert "history-graph" not in text and "trend-graph" in text
    for word in ("toggle", "numeric-input", "select-options", "perform-action"):
        assert word not in text
    tiles = [c for c in view["cards"][0]["cards"][2]["cards"]]
    assert all(t["icon_tap_action"] == {"action": "none"} for t in tiles)
    assert {t["tap_action"]["action"] for t in tiles} <= {"none", "more-info"}


def settings(r, locked=False):
    t = T[r["template_id"]]
    cards = views.settings_cards(r, t, views.generic_drawing(r, t), locked)
    tiles = [x for c in cards if c["type"] == "grid" for x in c["cards"]]
    return cards, {x["entity"]: x for x in tiles}


AHU = rec(
    "ahu_1",
    "ahu_economizer",
    SAT_SP="input_number.ahu_1_sat_sp",
    MIN_OA_SP="number.ahu_1_min_oa",
    SF_CMD="switch.ahu_1_sf",
    HTG_VALVE_CMD="sensor.ahu_1_hv",
    FREEZE_TRIP="input_boolean.ahu_1_frz",
    SAT="sensor.ahu_1_sat",
)


def test_settings_offer_boxes_and_toggles_for_writable_points():
    cards, tiles = settings(AHU)
    assert tiles["input_number.ahu_1_sat_sp"]["features"] == [
        {"type": "numeric-input", "style": "buttons"}
    ]
    assert tiles["number.ahu_1_min_oa"]["features"][0]["style"] == "buttons"  # box, no slider
    assert tiles["switch.ahu_1_sf"]["features"] == [{"type": "toggle"}]
    assert "features" not in tiles["sensor.ahu_1_hv"]  # read only in Home Assistant
    assert "sensor.ahu_1_sat" not in tiles  # feedback is not a setting
    assert "input_boolean.ahu_1_frz" not in tiles  # safety is never operable
    text = json.dumps(cards)
    assert "Protected (never operable)" in text and "Freeze" in text
    assert "slider" not in text


def test_locked_equipment_gets_no_controls():
    cards, tiles = settings(AHU, locked=True)
    assert all("features" not in t for t in tiles.values())
    assert "Locked" in json.dumps(cards)
    assert locked_equipment({"locked_equipment": " hx_303, ahu_1;\nrtu_2 "}) == {
        "hx_303",
        "ahu_1",
        "rtu_2",
    }
    assert locked_equipment({}) == set()


def test_configuration_page_lists_identity_map_and_checklist():
    r = {
        **AHU,
        "location": "Roof",
        "controller": {"reference": "CTL-1"},
        "checks": {"T1": {"result": "pass", "evidence": "ok | done"}},
    }
    view = views.configuration_view(r, T["ahu_economizer"])
    text = "\n".join(c["content"] for c in view["cards"][0]["cards"])
    assert "| Location | Roof |" in text and "CTL-1" in text
    assert "`input_number.ahu_1_sat_sp`" in text and "*unmapped*" in text
    assert "| T1 |" in text and "ok \\| done" in text  # table cells stay intact
    assert "🛡️" in text  # safety points marked
    for word in ("toggle", "numeric-input", "perform-action", "call-service"):
        assert word not in json.dumps(view)
