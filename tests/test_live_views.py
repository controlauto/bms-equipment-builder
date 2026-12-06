"""1.14.0: generated animations, live looks, Settings tab and Configuration page (synthetic)."""

import base64
import json

from screens import desktop_tiles, layouts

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
    found = layouts(view["cards"][0]["cards"])
    # The sensor gets a trend line; the setpoint helper and the command do not (Home Assistant
    # draws trend lines for sensors only), so they share their own row.
    assert [cols for _q, cols, _t in found] == [1, 1, 1, 2, 2, 2]
    tiles = found[0][2] + found[3][2]
    names = {t["entity"]: t["name"] for t in tiles}
    assert names["sensor.hx_1_swt"] == "Supply temp"  # the drawing's short label
    assert all(t["icon_tap_action"] == {"action": "none"} for t in tiles)
    assert {t["tap_action"]["action"] for t in tiles} <= {"none", "more-info"}


def settings(r, locked=False):
    t = T[r["template_id"]]
    cards = views.settings_cards(r, t, views.generic_drawing(r, t), locked)
    tiles = desktop_tiles(cards)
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
    assert "Protected points (never operable)" in text and "Freeze" in text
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
    assert "| Roof |" in text and "CTL-1" in text
    assert "`input_number.ahu_1_sat_sp`" in text and "*unmapped*" in text
    assert "| T1 |" in text and "ok \\| done" in text  # table cells stay intact
    assert "🛡️" in text  # safety points marked
    for word in ("toggle", "numeric-input", "perform-action", "call-service"):
        assert word not in json.dumps(view)


def test_longest_state_fits_its_value_box_on_every_screen():
    """'Not running' (5.31 em in Home Assistant's Roboto bold, measured) stays inside every
    value box on tablet and desktop widths; phones get no labels on the drawing."""
    import re

    sidebar = {"(min-width: 870px)": 272, "(min-width: 700px) and (max-width: 869px)": 16}
    for t in CATALOG["templates"]:
        r = rec("u_1", t["id"], **{p["tag"]: f"sensor.u_1_{p['tag'].lower()}" for p in t["points"]})
        d = views.generic_drawing(r, t)
        widths = [
            float(w)
            for w in re.findall(
                r'class="vbox" data-tag="[^"]+"><rect x="[\d.]+" y="[\d.]+" width="([\d.]+)"',
                d["svg"],
            )
        ]
        groups = [
            e
            for e in views.overlay(d, views.bindings_of(r, t))
            if e["type"] == "conditional" and e["conditions"][0]["condition"] == "screen"
        ]
        assert [g["conditions"][0]["media_query"] for g in groups] == list(
            sidebar
        )  # none for phones
        for g in groups:
            gutter = sidebar[g["conditions"][0]["media_query"]]
            k = float(re.search(r"\* ([\d.]+)\)", g["elements"][0]["style"]["font-size"]).group(1))
            for vw in (700, 768, 869) if gutter == 16 else (870, 1024, 1280, 1920, 2560):
                card = vw - gutter  # widest sidebar assumed; a collapsed one only adds room
                font = min(19, max(6, (vw - gutter) * k))
                scale = card / d["width"]
                assert 5.31 * font + 10 * scale <= min(widths) * scale, (t["id"], vw)


def test_unmapped_points_are_hidden_everywhere_but_configuration():
    r = rec("ahu_1", "ahu_economizer", SAT="sensor.ahu_1_sat", SF_PROOF="binary_sensor.ahu_1_sf")
    t = T["ahu_economizer"]
    d = views.generic_drawing(r, t)
    svg = d["svg"]
    assert "Unmapped" not in svg and 'data-tag="SAT"' in svg and 'data-tag="MAT"' not in svg
    assert ">SAT<" in svg and ">MAT<" not in svg and ">FRZ<" not in svg  # instruments too
    assert "Other points" not in svg  # nothing unmapped is listed under the drawing
    cards = views.equipment_cards(r, t, d)
    text = json.dumps(cards)
    assert "Unmapped" not in text and "sensor.ahu_1_sat" in text
    config = "\n".join(c["content"] for c in views.configuration_view(r, t)["cards"][0]["cards"])
    assert "*unmapped*" in config  # the engineering page still lists every point


def test_tile_layouts_leave_no_empty_cells():
    from screens import grid_cards

    for n in range(1, 12):
        for cols in (1, 2, 3, 4):
            card = views.filled_grid(
                [{"type": "tile", "entity": f"sensor.t{i}"} for i in range(n)], cols
            )
            grids = [card] if card["type"] == "grid" else card["cards"]
            for grid in grids:
                assert len(grid["cards"]) % grid["columns"] == 0, (n, cols)
            assert len(grid_cards(card)) == n


def test_drawing_is_only_as_tall_as_its_content():
    r = rec("hx_1", "hx_steam", SWT="sensor.hx_1_swt")
    d = pid.render(r, T["hx_steam"])
    assert d["height"] < 700  # no empty band above the legend
    full = pid.render(
        rec(
            "hx_1",
            "hx_steam",
            **{p["tag"]: f"sensor.x_{p['tag'].lower()}" for p in T["hx_steam"]["points"]},
        ),
        T["hx_steam"],
    )
    assert d["height"] <= full["height"]
