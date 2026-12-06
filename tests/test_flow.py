"""1.13.0: moving flow on P&IDs and system views, live values in system boxes (synthetic data)."""

import json
import re

from screens import desktop

from custom_components.bms_equipment_builder import art, pid, views
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.systems import clean_system

CATALOG = load_catalog()
TEMPLATES = {t["id"]: t for t in CATALOG["templates"]}


def rec(eid, template_id, *tags, name=None):
    return {
        "id": eid,
        "name": name or eid.upper(),
        "template_id": template_id,
        "bindings": {t: {"entity_id": f"sensor.{eid}_{t.lower()}"} for t in tags},
    }


def flows(record):
    t = TEMPLATES[record["template_id"]]
    drawing = views.generic_drawing(record, t)
    return drawing, views.flow_elements(drawing, views.bindings_of(record, t))


def conditions(elements):
    return [e["conditions"] for e in elements]


def on(entity):
    return {"condition": "state", "entity": entity, "state": "on"}


def test_hx_water_moves_only_from_run_proofs():
    drawing, _ = flows(rec("hx_1", "hx_steam"))
    assert set(drawing["flows"]) == {"pump_a", "pump_b", "loop", "primary"}
    # Commands alone never animate water.
    _, layers = flows(rec("hx_1", "hx_steam", "PUMP_A_CMD", "PUMP_B_CMD"))
    assert layers == []
    _, layers = flows(rec("hx_1", "hx_steam", "PUMP_A_PROOF", "PUMP_B_PROOF"))
    a, b = on("sensor.hx_1_pump_a_proof"), on("sensor.hx_1_pump_b_proof")
    assert sorted(map(json.dumps, conditions(layers))) == sorted(
        map(json.dumps, [[a], [b], [{"condition": "or", "conditions": [a, b]}]])
    )


def test_primary_flow_prefers_valve_feedback():
    _, layers = flows(rec("hx_1", "hx_steam", "VALVE_CMD"))
    assert conditions(layers) == [
        [{"condition": "numeric_state", "entity": "sensor.hx_1_valve_cmd", "above": 0.5}]
    ]
    _, layers = flows(rec("hx_1", "hx_steam", "VALVE_CMD", "VALVE_FB"))
    assert conditions(layers)[0][0]["entity"] == "sensor.hx_1_valve_fb"


def test_flow_layer_is_a_full_size_animated_svg_without_script():
    drawing, layers = flows(rec("hx_1", "hx_steam", "PUMP_A_PROOF"))
    image = layers[0]["elements"][0]
    assert image["style"]["width"] == "100%" and image["style"]["pointer-events"] == "none"
    assert image["tap_action"] == {"action": "none"}
    svg = views.flow_svg(drawing["flows"]["pump_a"]["paths"], drawing["width"], drawing["height"])
    assert f'viewBox="0 0 {drawing["width"]} {drawing["height"]}"' in svg
    assert "@keyframes" in svg and "stroke-dashoffset" in svg
    assert "<script" not in svg and "on" + "load" not in svg


def test_flow_layers_sit_under_values_and_status_looks():
    r = rec("hx_1", "hx_steam", "PUMP_A_PROOF", "SWT")
    t = TEMPLATES["hx_steam"]
    elements = desktop(views.overlay(views.generic_drawing(r, t), views.bindings_of(r, t)))
    kinds = [
        "flow"
        if e["type"] == "conditional" and e["elements"][0]["style"].get("width") == "100%"
        else e["type"]
        for e in elements
    ]
    assert kinds.index("state-label") > max(i for i, k in enumerate(kinds) if k == "flow")


def test_ahu_air_and_coil_water():
    r = rec("ahu_1", "ahu_economizer", "SF_PROOF", "HTG_VALVE_CMD", "CLG_VALVE_CMD")
    drawing, layers = flows(r)
    assert {"supply_air", "return_air", "heat_water", "cool_water"} <= set(drawing["flows"])
    assert {"hot_water", "chilled_water"} <= set(drawing["media"])
    by_cond = {json.dumps(c) for c in conditions(layers)}
    assert json.dumps([on("sensor.ahu_1_sf_proof")]) in by_cond  # supply and return air
    assert (
        json.dumps(
            [{"condition": "numeric_state", "entity": "sensor.ahu_1_htg_valve_cmd", "above": 0.5}]
        )
        in by_cond
    )


def test_no_value_box_overlaps_another_box_or_a_machine():
    def hit(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    for t in CATALOG["templates"]:
        r = rec("u_1", t["id"], *[p["tag"] for p in t["points"]])
        d = pid.render(r, t)
        boxes = [
            (float(x), float(y), float(x) + float(w), float(y) + 46)
            for x, y, w in re.findall(
                r'class="vbox" data-tag="[^"]+"><rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)"',
                d["svg"],
            )
        ]
        machines = []
        for sym in d["symbols"].values():
            if sym["kind"] not in art.BOXES:
                continue
            x0, y0, x1, y1 = art.BOXES[sym["kind"]]
            if sym["mirror"]:
                x0, x1 = -x1, -x0
            k = sym["scale"]
            machines.append(
                (sym["x"] + x0 * k, sym["y"] + y0 * k, sym["x"] + x1 * k, sym["y"] + y1 * k)
            )
        for i, a in enumerate(boxes):
            assert not any(hit(a, b) for b in boxes[i + 1 :]), t["id"]
            assert not any(hit(a, m) for m in machines), t["id"]


ITEMS = {
    "hx_1": rec("hx_1", "hx_steam", "SWT", "RWT", "PUMP_A_PROOF", "PUMP_B_PROOF", name="HX One"),
    "ahu_1": rec(
        "ahu_1", "ahu_economizer", "SAT", "MAT", "SF_PROOF", "HTG_VALVE_CMD", name="AHU One"
    ),
}
LOOP = {
    "id": "loop",
    "name": "Loop",
    "members": ["hx_1", "ahu_1"],
    "connections": [
        {
            "from": {"equipment": "hx_1", "port": "secondary_supply_out"},
            "to": {"equipment": "ahu_1", "port": "heating_coil_supply_in"},
            "medium": "hot_water",
            "confirmed": True,
        }
    ],
}


def system_config():
    s = clean_system(LOOP, ITEMS, CATALOG)
    members = [(ITEMS[e], TEMPLATES[ITEMS[e]["template_id"]]) for e in s["members"]]
    drawings = {r["id"]: (views.generic_drawing(r, t), None) for r, t in members}
    return views.system_config(s, members, drawings, {}, "bms-sys-loop")


def test_system_boxes_show_live_values_and_names():
    config = system_config()
    overview = config["views"][0]["cards"][0]["cards"]
    labels = [e["entity"] for e in desktop(overview[1]["elements"]) if e["type"] == "state-label"]
    assert "sensor.hx_1_swt" in labels and "sensor.ahu_1_sat" in labels
    text = overview[0]["content"]
    assert "HX One · Secondary supply → AHU One · Heating coil supply (Hot water)" in text
    assert "secondary_supply_out" not in text


def test_system_value_labels_are_distinct():
    s = clean_system(LOOP, ITEMS, CATALOG)
    sp = {"WATER_SP": {"entity_id": "sensor.hx_1_sp"}}
    hx = {**ITEMS["hx_1"], "bindings": {**ITEMS["hx_1"]["bindings"], **sp}}
    over = views.system_overview(
        s, [(hx, TEMPLATES["hx_steam"]), (ITEMS["ahu_1"], TEMPLATES["ahu_economizer"])]
    )
    labels = [label for label, _tag in over["values"]["hx_1"]]
    assert len(labels) == len(set(labels)), labels


def test_system_connection_moves_with_the_pumps_of_its_loop():
    overview = system_config()["views"][0]["cards"][0]["cards"][1]
    layers = [e for e in desktop(overview["elements"]) if e["type"] == "conditional"]
    assert len(layers) == 1
    cond = layers[0]["conditions"][0]
    assert cond["condition"] == "or"
    assert {c["entity"] for c in cond["conditions"]} == {
        "sensor.hx_1_pump_a_proof",
        "sensor.hx_1_pump_b_proof",
    }
    for word in ("call-service", "perform-action", "toggle", "javascript"):
        assert word not in json.dumps(overview)
