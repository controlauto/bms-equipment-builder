"""1.10.0: reuse of an existing local drawing (synthetic drawing and dashboard)."""

from threading import get_ident

from screens import desktop

from custom_components.bms_equipment_builder import _drawing, views
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import template_by_id

CATALOG = load_catalog()
HX = template_by_id(CATALOG, "hx_steam")

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 500" onload="alert(1)">
<script>alert(1)</script>
<foreignObject><div>x</div></foreignObject>
<image href="https://example.invalid/x.png"/>
<g id="tt_sup" class="inst"><circle cx="800" cy="200" r="20"/></g>
<text id="sup_val" x="830" y="210">--</text>
<g id="pump1" transform="translate(300 250) scale(.5)"><circle cx="0" cy="0" r="40"/></g>
<g id="spun" transform="rotate(30)"><text id="ret_val" x="100" y="100">--</text></g>
<text id="cmd_val" x="500" y="80" style="text-anchor:middle">--</text>
</svg>"""

DASHBOARD = {
    "views": [
        {"path": "home", "cards": [{"type": "markdown", "content": "x"}]},
        {
            "path": "hx-9",
            "title": "HX-9",
            "sections": [
                {
                    "cards": [
                        {
                            "type": "vertical-stack",
                            "cards": [
                                {
                                    "type": "custom:floorplan-card",
                                    "config": {
                                        "image": "/local/drawings/unit9.svg?v=2",
                                        "stylesheet": "/local/drawings/style.css",
                                        "rules": [
                                            {"element": "sup_val", "entity": "sensor.hx9_swt"},
                                            {
                                                "element": "tt_sup",
                                                "entities": [
                                                    "sensor.hx9_swt",
                                                    "binary_sensor.hx9_trip",
                                                ],
                                            },
                                            {
                                                "element": "pump1",
                                                "entities": [
                                                    "binary_sensor.hx9_pa_run",
                                                    "binary_sensor.hx9_pa_cmd",
                                                ],
                                            },
                                            {"element": "ret_val", "entity": "sensor.hx9_rwt"},
                                            {"element": "cmd_val", "entity": "sensor.hx9_valve"},
                                            {"element": "missing_el", "entity": "sensor.hx9_dp"},
                                        ],
                                    },
                                }
                            ],
                        }
                    ]
                }
            ],
        },
    ]
}


def record():
    return {
        "id": "hx_9",
        "name": "HX-9",
        "template_id": "hx_steam",
        "bindings": {
            "SWT": {"entity_id": "sensor.hx9_swt"},
            "RWT": {"entity_id": "sensor.hx9_rwt"},
            "VALVE_CMD": {"entity_id": "sensor.hx9_valve"},
            "PUMP_A_PROOF": {"entity_id": "binary_sensor.hx9_pa_run"},
            "WATER_DP": {"entity_id": "sensor.hx9_dp"},
            "OAT": {"entity_id": "sensor.outdoor"},
        },
    }


def source():
    sources = views.view_sources({"lovelace": DASHBOARD})
    assert len(sources) == 1
    return sources[0]


def test_view_sources_find_nested_floorplans():
    s = source()
    assert s["link"] == "/lovelace/hx-9"
    assert s["image"] == "/local/drawings/unit9.svg?v=2"
    assert {
        "element": "pump1",
        "entities": ["binary_sensor.hx9_pa_cmd", "binary_sensor.hx9_pa_run"],
    } in s["links"]
    assert views.match_source([s], record(), HX) is s
    other = {**record(), "bindings": {"SWT": {"entity_id": "sensor.other"}}}
    assert views.match_source([s], other, HX) is None


def test_reuse_places_only_verified_points():
    d = views.reuse_drawing(source(), SVG, ".inst circle{stroke:#fff}", record(), HX)
    a = d["anchors"]
    assert a["SWT"]["status"] == "verified" and a["SWT"]["element"] == "sup_val"
    assert (a["SWT"]["x"], a["SWT"]["y"]) == (830.0, 204.0)
    assert a["VALVE_CMD"]["status"] == "verified" and a["VALVE_CMD"]["anchor"] == "middle"
    assert a["PUMP_A_PROOF"]["status"] == "candidate"  # element shared by several entities
    assert (a["PUMP_A_PROOF"]["x"], a["PUMP_A_PROOF"]["y"]) == (300.0, 284.0)
    assert a["RWT"]["status"] == "unplaced"  # rotated: position not certain
    assert a["WATER_DP"]["status"] == "unplaced"  # element not in the drawing
    assert a["OAT"]["status"] == "unplaced"  # never referenced by the view
    elements = desktop(views.overlay(d, views.bindings_of(record(), HX)))
    assert {e["entity"] for e in elements} == {"sensor.hx9_swt", "sensor.hx9_valve"}
    assert d["source"] == {"link": "/lovelace/hx-9", "title": "HX-9"}


def test_points_sharing_an_element_are_stacked():
    r = record()
    r["bindings"]["PUMP_A_CMD"] = {"entity_id": "binary_sensor.hx9_pa_cmd"}
    a = views.reuse_drawing(source(), SVG, None, r, HX)["anchors"]
    assert a["PUMP_A_CMD"]["element"] == a["PUMP_A_PROOF"]["element"] == "pump1"
    assert a["PUMP_A_PROOF"]["y"] - a["PUMP_A_CMD"]["y"] == 24


def test_candidate_is_placed_once_accepted():
    d = views.reuse_drawing(source(), SVG, None, record(), HX, accepted={"PUMP_A_PROOF"})
    assert d["anchors"]["PUMP_A_PROOF"]["status"] == "accepted"
    elements = desktop(views.overlay(d, views.bindings_of(record(), HX)))
    assert "binary_sensor.hx9_pa_run" in {e["entity"] for e in elements}


def test_reused_drawing_is_sanitised_and_blanked():
    svg = views.reuse_drawing(
        source(), SVG, "@import url(https://x.invalid/a.css); .a{}", record(), HX
    )["svg"]
    low = svg.lower()
    assert "<script" not in low and "onload" not in low and "foreignobject" not in low
    assert "example.invalid" not in svg and "x.invalid" not in svg
    assert 'id="sup_val"' in svg and ">--<" in svg.split('id="ret_val"')[1][:40]  # untouched
    assert svg.split('id="sup_val"')[1].split("</")[0].endswith(">")  # value text blanked


def test_cards_link_to_original_view_and_list_off_drawing_points():
    d = views.reuse_drawing(source(), SVG, None, record(), HX)
    cards = views.equipment_cards(record(), HX, d, d["source"])
    assert "[Open original view](/lovelace/hx-9)" in cards[0]["content"]
    notes = cards[-1]["content"]
    assert "Not placed on the drawing" in notes and "Pump A proof" in notes
    assert "Unmapped" not in notes  # unmapped points are hidden on dashboards


def test_only_local_files_are_read():
    assert views._local_path("/local/drawings/a.svg?v=1") == "drawings/a.svg"
    for bad in (
        "/local/../secrets.yaml",
        "https://x.invalid/a.svg",
        "/api/x",
        "/local/a\\b.svg",
        None,
    ):
        assert views._local_path(bad) is None


def test_unusable_drawings_fall_back():
    assert views.reuse_drawing(source(), "<html/>", None, record(), HX) is None
    assert views.reuse_drawing(source(), "not xml", None, record(), HX) is None
    no_match = {**record(), "bindings": {"SWT": {"entity_id": "sensor.zz"}}}
    assert views.reuse_drawing(source(), SVG, None, no_match, HX) is None


async def test_drawing_reuse_runs_in_executor(hass, monkeypatch):
    source_drawing = source()
    original = views.reuse_drawing
    loop_thread = get_ident()
    threads = []

    def tracked(*args):
        threads.append(get_ident())
        return original(*args)

    monkeypatch.setattr(views, "reuse_drawing", tracked)
    monkeypatch.setattr(
        "custom_components.bms_equipment_builder._read_local",
        lambda _hass, path: SVG if ".svg" in path else ".inst circle{stroke:#fff}",
    )
    drawing, origin = await _drawing(hass, record(), HX, sources=[source_drawing])
    assert origin == {"link": "/lovelace/hx-9", "title": "HX-9"}
    assert drawing["anchors"]["SWT"]["status"] == "verified"
    assert len(threads) == 1 and threads[0] != loop_thread
