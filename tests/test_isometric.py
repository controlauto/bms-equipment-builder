"""1.22.0: isometric drawing next to the P&ID, with a selector (synthetic names only)."""

from pathlib import Path
import re

import pytest

from custom_components.bms_equipment_builder import insights, isometric, pid, views
from custom_components.bms_equipment_builder.catalog import load_catalog

T = {t["id"]: t for t in load_catalog()["templates"]}
FRONTEND = Path(isometric.__file__).parent / "frontend"
POINTS = {
    "OAT": "sensor.u_oat",
    "MAT": "sensor.u_mat",
    "SAT": "sensor.u_sat",
    "SAT_SP": "sensor.u_sp",
    "OA_DAMPER": "sensor.u_oa",
    "HTG_VALVE_CMD": "sensor.u_heat",
    "SF_PROOF": "binary_sensor.u_proof",
    "FREEZE_TRIP": "binary_sensor.u_freeze",
    "MIN_OA_SP": "number.u_min_oa",
}
SECTIONS = {
    "status": [
        ("sensor.u_status", "Unified Status"),
        ("binary_sensor.u_econ", "Economizer Active"),
        ("binary_sensor.u_ovr", "Output Override Active"),
    ],
    "process": [("sensor.u_amps", "Fan Current")],
    "alarms": [
        ("binary_sensor.u_offline", "Controller Offline"),
        ("binary_sensor.u_ct", "Fan CT Alarm"),
        ("binary_sensor.u_freeze", "Freeze Alarm"),
    ],
}
INFO = {"sensor.u_amps": {"unit": "A"}}


def rec(template_id="ahu_economizer", points=POINTS, **extra):
    return {
        "id": "u_1",
        "name": "UNIT-1",
        "template_id": template_id,
        "bindings": {tag: {"entity_id": e} for tag, e in points.items()},
        **extra,
    }


def page_of(record, **kwargs):
    t = T[record["template_id"]]
    args = {"sections": SECTIONS, "info": INFO, **kwargs}
    return views.machine_view(record, t, views.generic_drawing(record, t), **args)


def cards(view):
    return list(views._walk_cards(view["cards"]))


def iso_of(record, **kwargs):
    return views.isometric_of(page_of(record, **kwargs))


@pytest.mark.parametrize("style", ["native", "enhanced"])
def test_page_offers_both_drawings_behind_a_selector(style):
    found = cards(page_of(rec(), style=style))
    switch = next(c for c in found if c.get("type") == isometric.SWITCH)
    assert [c["type"] for c in switch["cards"]] == ["picture-elements", isometric.AHU]
    assert switch["keys"] == ["pid", "isometric"] and switch["default"] == "pid"
    assert switch["machine"] == "u_1"
    assert ("card_mod" in switch["cards"][0]) == (style == "enhanced")


def test_option_picks_one_drawing():
    types = [c.get("type") for c in cards(page_of(rec(), pid_views="pid"))]
    assert "picture-elements" in types and isometric.AHU not in types
    types = [c.get("type") for c in cards(page_of(rec(), pid_views="isometric"))]
    assert isometric.AHU in types and "picture-elements" not in types
    assert isometric.SWITCH not in types


def test_other_equipment_and_unmapped_units_keep_the_pid_alone():
    hx = rec("hx_steam", {"SWT": "sensor.h_swt"})
    for record in (hx, rec(points={})):
        for choice in isometric.VIEWS:
            types = [c.get("type") for c in cards(page_of(record, pid_views=choice))]
            assert "picture-elements" in types
            assert isometric.AHU not in types and isometric.SWITCH not in types


def test_entities_alarms_and_extra_points():
    iso = iso_of(rec())
    ents = iso["entities"]
    assert ents["outdoor"] == "sensor.u_oat" and ents["proof"] == "binary_sensor.u_proof"
    assert ents["status"] == "sensor.u_status" and ents["amps"] == "sensor.u_amps"
    assert ents["economizer"] == "binary_sensor.u_econ"
    assert ents["override"] == "binary_sensor.u_ovr"
    assert ents["offline"] == "binary_sensor.u_offline"
    assert "ret" not in ents  # unmapped: not drawn
    # every alarm once, by name; the offline one is the machine's status
    assert [a["entity"] for a in iso["alarms"]] == ["binary_sensor.u_freeze", "binary_sensor.u_ct"]
    # mapped, but with no place on the drawing: listed under it
    assert [e["entity"] for e in iso["extra"]] == ["number.u_min_oa"]


def test_every_mapped_point_is_shown_somewhere():
    for tid in ("ahu_heat", "ahu_cool", "ahu_economizer", "ahu_vav", "ahu_constant"):
        points = {p["tag"]: f"sensor.x_{p['tag'].lower()}" for p in T[tid]["points"]}
        iso = iso_of(rec(tid, points), sections={}, info={})
        shown = set(iso["entities"].values())
        shown |= {e["entity"] for e in iso["alarms"] + iso["extra"]}
        assert shown == set(points.values()), tid


def test_motor_current_is_never_guessed():
    two = {**SECTIONS, "process": [("sensor.u_amps", "A"), ("sensor.u_amps2", "B")]}
    info = {"sensor.u_amps": {"unit": "A"}, "sensor.u_amps2": {"unit": "A"}}
    assert "amps" not in iso_of(rec(), sections=two, info=info)["entities"]
    with_return_fan = rec(points={**POINTS, "RF_PROOF": "binary_sensor.u_rf"})
    assert "amps" not in iso_of(with_return_fan)["entities"]


def test_coils_follow_the_template_and_the_preheat_sensor():
    assert iso_of(rec())["heating"] == "main" and iso_of(rec())["cooling"] is True
    pre = rec(points={**POINTS, "PREHEAT_TEMP": "sensor.u_pre"})
    assert iso_of(pre)["heating"] == "preheat"
    assert iso_of(rec("ahu_heat"))["cooling"] is False
    assert iso_of(rec("ahu_cool", {"SAT": "sensor.u_sat"}))["heating"] is None
    assert "PREHEAT_TEMP" not in {p["tag"] for p in T["ahu_cool"]["points"]}


def test_pid_and_isometric_agree_on_the_preheat_coil():
    def coil_x(record):
        drawing = pid.render(record, T[record["template_id"]])
        return next(d["x"] for d in drawing["dynamics"] if d.get("coil") == "heat")

    assert coil_x(rec()) > 330  # after the mixing box
    pre = rec(points={**POINTS, "PREHEAT_TEMP": "sensor.u_pre"})
    assert 120 < coil_x(pre) < 330  # between the outdoor damper and the mixing box


def test_output_modes_need_a_link():
    sensors = {
        "sensor.m_oa": {"point_entity_id": "sensor.u_oa"},
        "sensor.m_heat": {"point_entity_id": "sensor.raw_heat"},
        "sensor.m_fan": {"point_entity_id": "switch.raw_fan"},
    }
    assert iso_of(rec(), overrides=sensors)["modes"] == {"oa": "sensor.m_oa"}
    linked = rec(
        output_overrides=[
            {"mode_entity": "sensor.m_fan", "entities": ["binary_sensor.u_proof"]},
            {"mode_entity": "sensor.m_oa", "off": True, "reason": "not wired"},
        ]
    )
    assert iso_of(linked, overrides=sensors)["modes"] == {"fan": "sensor.m_fan"}


def test_mixed_air_rule_uses_the_preheated_stream():
    class Points:
        def __init__(self, **values):
            self.meta = self.values = values

        def num(self, tag):
            return self.values.get(tag)

        def flag(self, tag):
            return True

        def steady(self, tag):
            return 3600

    plain = insights._air_handler_rules(Points(MAT=40, OAT=10, RAT=70))
    assert plain == []
    pre = insights._air_handler_rules(Points(MAT=40, OAT=10, RAT=70, PREHEAT_TEMP=55))
    assert pre[0]["rule"] == "ahu_mixed_air_range" and "PREHEAT_TEMP" in pre[0]["points"]


def test_drawing_cards_are_self_contained_and_read_only():
    code = (FRONTEND / "pid-cards.js").read_text(encoding="utf-8")
    art = (FRONTEND / "ahu-isometric-art.js").read_text(encoding="utf-8")
    assert "callService" not in code and "callWS" not in code
    for text in (code, art):
        urls = set(re.findall(r"https?://[^\s\"'`)]+", text))
        assert urls <= {"http://www.w3.org/2000/svg"}
    assert "<script" not in art and "foreignObject" not in art
    refs = set(re.findall(r'(?:href="#|url\(#)([\w-]+)', art))
    assert refs <= set(re.findall(r'\bid="([\w-]+)"', art))
    for tag in (isometric.SWITCH, isometric.AHU):
        assert f'customElements.define("{tag.removeprefix("custom:")}"' in code
