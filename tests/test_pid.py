"""1.10.0: individual P&ID views for every template (synthetic equipment only)."""

import base64
import json
import re
import xml.dom.minidom

import pytest

from screens import desktop

from custom_components.bms_equipment_builder import views
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import template_by_id
from custom_components.bms_equipment_builder.pid import ports, render

CATALOG = load_catalog()


def rec(template_id, *tags, name="UNIT-1", eid="unit_1"):
    return {
        "id": eid,
        "name": name,
        "template_id": template_id,
        "bindings": {t: {"entity_id": f"sensor.{eid}_{t.lower()}"} for t in tags},
    }


def tpl(template_id):
    return template_by_id(CATALOG, template_id)


def all_actions(obj):
    """Every *_action dict anywhere in a dashboard config."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.endswith("_action") and isinstance(v, dict):
                yield v
            yield from all_actions(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_actions(v)


@pytest.mark.parametrize("template", CATALOG["templates"], ids=lambda t: t["id"])
def test_every_template_draws_every_point(template):
    tags = [p["tag"] for p in template["points"]]
    drawing = render(rec(template["id"], *tags[::2]), template)
    xml.dom.minidom.parseString(drawing["svg"])  # well-formed
    assert set(drawing["anchors"]) == set(tags)
    assert "<script" not in drawing["svg"].lower()
    for a in drawing["anchors"].values():
        assert 0 <= a["x"] <= drawing["width"] and 0 <= a["y"] <= drawing["height"]


def test_ahu_variants_follow_their_points():
    cool = render(rec("ahu_cool"), tpl("ahu_cool"))["svg"]
    heat = render(rec("ahu_heat"), tpl("ahu_heat"))["svg"]
    both = render(rec("ahu_economizer"), tpl("ahu_economizer"))["svg"]
    assert 'class="coil cool"' in cool and 'class="coil heat"' not in cool
    assert 'class="coil heat"' in heat and 'class="coil cool"' not in heat
    assert 'class="coil heat"' in both and 'class="coil cool"' in both


def test_water_to_water_hx_has_two_water_circuits_and_no_steam():
    drawing = render(rec("hx_water"), tpl("hx_water"))
    assert {"hot_water", "water"} <= set(drawing["media"])
    assert "steam" not in drawing["media"] and "condensate" not in drawing["media"]
    assert 'class="trap"' not in drawing["svg"]


@pytest.mark.parametrize(
    ("template_id", "pumps"), [("pump_single", 1), ("pump_duplex", 2), ("pump_triplex", 3)]
)
def test_pump_stations_draw_pumps_in_parallel(template_id, pumps):
    drawing = render(rec(template_id), tpl(template_id))
    assert drawing["svg"].count('data-art="pump_') == pumps
    xs = {s["x"] for s in drawing["symbols"].values()}
    assert len(xs) == 1  # same column: in parallel between the two headers


def test_steam_hx_acceptance():
    """Valve on the steam line, command and measured position apart, trap on condensate,
    temperatures on supply and return, run proof per pump, trend under the drawing."""
    t = tpl("hx_steam")
    r = rec(t["id"], "SWT", "RWT", "VALVE_CMD", "VALVE_FB", "PUMP_A_PROOF", "PUMP_B_PROOF")
    r["trend_points"] = ["SWT", "RWT", "VALVE_CMD"]
    drawing = views.generic_drawing(r, t)
    svg = drawing["svg"]
    steam = re.search(r'class="pipe steam" d="M1170 110 H([\d.]+) V([\d.]+)"', svg)
    assert steam, "steam line from the supply into the shell"
    vx = float(steam.group(1))
    body = re.search(r'<g class="valve"><path class="vbody" d="M([\d.]+) ([\d.]+)', svg)
    assert float(body.group(1)) + 14 == vx  # valve body centred on the steam line
    assert 110 < float(body.group(2)) + 16 < float(steam.group(2))  # between header and shell
    assert 'class="art hx"' in svg  # shell-and-tube exchanger
    assert 'class="pipe condensate"' in svg and 'class="trap"' in svg
    a = drawing["anchors"]
    assert a["VALVE_CMD"]["label"] == "Valve command"
    assert a["VALVE_FB"]["label"] == "Valve position (measured)"
    assert (a["VALVE_CMD"]["x"], a["VALVE_CMD"]["y"]) != (a["VALVE_FB"]["x"], a["VALVE_FB"]["y"])
    assert a["SWT"]["label"] == "Supply temp" and a["RWT"]["label"] == "Return temp"
    syms = drawing["symbols"]
    assert syms["pump_a"]["proof"] == "PUMP_A_PROOF" and syms["pump_b"]["proof"] == "PUMP_B_PROOF"
    cards = views.equipment_view(r, t, drawing)["cards"][0]["cards"]
    kinds = [c["type"] for c in cards]
    assert "history-graph" not in kinds  # compact tile trends instead of large graphs
    assert kinds.index("picture-elements") < kinds.index("conditional")


def test_only_command_mapped_shows_only_command():
    t = tpl("hx_steam")
    r = rec(t["id"], "VALVE_CMD")
    drawing = views.generic_drawing(r, t)
    labels = [
        e
        for e in desktop(views.overlay(drawing, views.bindings_of(r, t)))
        if e["type"] == "state-label"
    ]
    assert [e["entity"] for e in labels] == ["sensor.unit_1_valve_cmd"]
    # Unmapped points are hidden on the drawing but kept for review.
    assert 'data-tag="VALVE_FB"' not in drawing["svg"] and "Unmapped" not in drawing["svg"]
    assert drawing["anchors"]["VALVE_FB"]["status"] == "unmapped"
    assert drawing["anchors"]["VALVE_FB"]["kind"] == "hidden"


def test_pump_without_run_proof_is_never_shown_running():
    t = tpl("hx_steam")
    only_cmd = rec(t["id"], "PUMP_A_CMD")
    elements = desktop(
        views.overlay(views.generic_drawing(only_cmd, t), views.bindings_of(only_cmd, t))
    )
    assert not [e for e in elements if e["type"] == "conditional"]
    with_proof = rec(t["id"], "PUMP_A_CMD", "PUMP_A_PROOF")
    elements = desktop(
        views.overlay(views.generic_drawing(with_proof, t), views.bindings_of(with_proof, t))
    )
    conditional = [e for e in elements if e["type"] == "conditional"]
    flows = [e for e in conditional if e["elements"][0]["style"].get("width") == "100%"]
    running = [e for e in conditional if e not in flows]
    assert len(running) == 1
    assert running[0]["conditions"] == [
        {"condition": "state", "entity": "sensor.unit_1_pump_a_proof", "state": "on"}
    ]
    # Water moves in pump A's branch and the common loop, both from the same run proof.
    assert len(flows) == 2
    assert all(
        f["conditions"]
        == [{"condition": "state", "entity": "sensor.unit_1_pump_a_proof", "state": "on"}]
        for f in flows
    )


def test_unmapped_unavailable_and_zero_stay_distinct():
    """Unmapped is hidden; mapped points are live state labels, never a static value."""
    t = tpl("pump_single")
    r = rec(t["id"], "P1_AMPS")
    drawing = views.generic_drawing(r, t)
    amps = drawing["svg"].split('data-tag="P1_AMPS"')[1].split("</g>")[0]
    assert "Unmapped" not in amps and ">0<" not in amps
    assert 'data-tag="PRESSURE"' not in drawing["svg"]  # unmapped: no box, no instrument
    assert ">DIS<" not in drawing["svg"]
    labels = [
        e
        for e in desktop(views.overlay(drawing, views.bindings_of(r, t)))
        if e["type"] == "state-label"
    ]
    assert [e["entity"] for e in labels] == ["sensor.unit_1_p1_amps"]  # HA renders 0 / Unavailable


@pytest.mark.parametrize("template", CATALOG["templates"], ids=lambda t: t["id"])
def test_views_are_monitoring_only(template):
    r = rec(template["id"], *[p["tag"] for p in template["points"]])
    r["bindings"]["SF_CMD"] = {"entity_id": "switch.unit_1_fan"}
    view = views.equipment_view(r, template, views.generic_drawing(r, template))
    text = json.dumps(view)
    for word in ("call-service", "perform-action", "toggle", "javascript", "service"):
        assert word not in text
    for action in all_actions(view):
        assert action["action"] in ("none", "more-info")
    for el in desktop(json.loads(text)["cards"][0]["cards"][1]["elements"]):
        if el.get("entity", "").startswith("switch."):
            assert el["tap_action"] == {"action": "none"}


def test_ports_follow_variants():
    assert {p["id"] for p in ports(tpl("ahu_cool"))} >= {"cooling_coil_supply_in"}
    assert "heating_coil_supply_in" not in {p["id"] for p in ports(tpl("ahu_cool"))}
    steam = {p["id"]: p for p in ports(tpl("hx_steam"))}
    assert steam["steam_in"]["medium"] == "steam"
    assert steam["condensate_out"]["medium"] == "condensate"
    assert steam["secondary_supply_out"]["direction"] == "out"


def _decode(uri):
    return base64.b64decode(uri.split(",", 1)[1]).decode()


def test_running_and_fault_looks_come_only_from_proof_and_fault():
    t = tpl("pump_duplex")
    r = rec(t["id"], "P1_CMD", "P1_PROOF", "P1_FAULT", "P2_CMD")
    elements = desktop(views.overlay(views.generic_drawing(r, t), views.bindings_of(r, t)))
    looks = [e for e in elements if e["type"] == "conditional"]
    assert [c["conditions"][0]["entity"] for c in looks] == [
        "sensor.unit_1_p1_proof",
        "sensor.unit_1_p1_fault",
    ]
    run, fault = (_decode(c["elements"][0]["image"]) for c in looks)
    assert 'class="art run"' in run and 'class="art fault"' in fault
    assert 'viewBox="0 0 ' in run and 'width="' in run  # intrinsic size, origin at 0,0
    for c in looks:
        el = c["elements"][0]
        assert el["type"] == "image" and el["tap_action"] == {"action": "none"}
        assert el["style"]["transform"] == "translate(-50%, -50%)"


def test_symbols_are_detailed_artwork():
    svg = render(rec("hx_steam"), tpl("hx_steam"))["svg"]
    for part in (
        'class="cast"',
        'class="motor"',
        'class="guard"',
        'class="eye"',
        'class="tube"',
        'class="baffle"',
        'class="saddle"',
    ):
        assert part in svg, part
    assert 'class="prop"' in render(rec("tower_single"), tpl("tower_single"))["svg"]
    assert 'class="ring"' in render(rec("ahu_cool"), tpl("ahu_cool"))["svg"]


def test_preview_marks_only_mapped_points():
    t = tpl("hx_steam")
    r = rec(t["id"], "SWT")
    d = views.generic_drawing(r, t)
    assert d["anchors"]["SWT"]["status"] == "template"
    assert d["anchors"]["VALVE_FB"]["status"] == "unmapped"
    preview = _decode(views.preview_svg(d))
    assert ">SWT<" in preview and ">VALVE_FB<" not in preview
