"""Guardrails: generated artefacts must never carry control, services or deployment."""

import xml.etree.ElementTree as ET
import io
import json
import zipfile
import base64

import pytest
import yaml

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import clean_record, export_bundle
from custom_components.bms_equipment_builder.wizard import (
    dashboard_config,
    system_dashboard,
    template_sheet,
)

CATALOG = load_catalog()
TEMPLATES = CATALOG["templates"]
FORBIDDEN_KEYS = {
    "action",
    "actions",
    "service",
    "services",
    "service_template",
    "automation",
    "script",
    "trigger",
    "triggers",
    "tap_action_service",
}


def fully_bound(template):
    """A record with every point bound to a fake entity and every unit reviewed."""
    bindings = {}
    for point in template["points"]:
        domain = "binary_sensor" if point["data_type"] == "binary" else "sensor"
        bindings[point["tag"]] = {
            "protocol": "ha_entity",
            "entity_id": f"{domain}.safety_{point['tag'].lower()}",
            "unit_verified": True,
        }
    record = {
        "id": "safety_unit",
        "name": "Safety unit",
        "template_id": template["id"],
        "protocol": "ha_entity",
        "bindings": bindings,
        "trend_points": list(template["trends"]),
    }
    return clean_record(record, CATALOG)


def keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key).lower()
            yield from keys(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from keys(value)


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t["id"])
def test_export_bundle_is_reference_only(template):
    record = fully_bound(template)
    bundle = export_bundle(record, template)
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(bundle["content"])))
    files = {name: archive.read(name).decode() for name in archive.namelist()}

    package = yaml.safe_load(files[f"packages/bms/{record['id']}.yaml"])
    assert set(package) <= {"template", "homeassistant"}
    assert not FORBIDDEN_KEYS & set(keys(package))

    dashboard = yaml.safe_load(files[f"dashboards/bms/{record['id']}.yaml"])
    cards = [c for view in dashboard["views"] for c in view["cards"]]
    assert {c["type"] for c in cards} <= {"markdown", "picture"}
    for card in cards:
        for key in ("tap_action", "hold_action", "double_tap_action"):
            assert card.get(key, {"action": "none"}) == {"action": "none"}

    point_map = json.loads(files[f"bms/point_maps/{record['id']}.json"])
    assert all(p["write_enabled"] is False for p in point_map["points"])
    commissioning = json.loads(files[f"bms/commissioning/{record['id']}.json"])
    assert commissioning["approved_for_deployment"] is False
    plans = json.loads(files[f"bms/commissioning/{record['id']}-alarms-trends.json"])
    assert all(a["enabled"] is False for a in plans["alarms"])
    assert all(t["enabled"] is False for t in plans["trends"])
    logic = json.loads(files[f"bms/soo/{record['id']}-logic-plan.json"])
    assert logic["deployment"] == "disabled"


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t["id"])
def test_native_dashboard_is_read_only(template):
    config = dashboard_config(fully_bound(template), template)
    overview, details = config["views"]
    assert overview["path"] == "overview" and overview["type"] == "panel"
    (stack,) = overview["cards"]
    assert stack["type"] == "vertical-stack"
    diagram, *trends = stack["cards"]
    assert diagram["type"] == "picture-elements"
    svg = ET.fromstring(base64.b64decode(diagram["image"].split(",")[1]))
    assert svg.tag.endswith("svg")
    assert diagram["elements"]
    bindings = fully_bound(template)["bindings"]
    mapped = {item["entity_id"] for item in bindings.values()}
    for element in diagram["elements"]:
        assert element["type"] == "state-label" and element["entity"] in mapped
        for action in ("tap_action", "hold_action", "double_tap_action"):
            assert element[action] == {"action": "none"}
        assert not FORBIDDEN_KEYS.intersection(
            keys(
                {
                    k: v
                    for k, v in element.items()
                    if k not in ("tap_action", "hold_action", "double_tap_action")
                }
            )
        )
    assert all(card["type"] == "history-graph" for card in trends)
    assert {c["type"] for c in details["cards"]} <= {"markdown", "history-graph"}
    assert not FORBIDDEN_KEYS.intersection(keys(details))


def test_combined_dashboard_preserves_identity_and_original_navigation():
    first, second = [fully_bound(t) for t in TEMPLATES[:2]]
    first.update(id="unit_one", dashboard_url="/test-process/view-one")
    second.update(id="unit_two", bindings={}, trend_points=[])
    combined = system_dashboard([first, second], CATALOG)
    overview, one, two = combined["config"]["views"]
    assert [one["path"], two["path"]] == ["unit-unit-one", "unit-unit-two"]
    diagrams = [c for c in overview["cards"][0]["cards"] if c["type"] == "picture-elements"]
    assert len(diagrams) == 2
    assert diagrams[0]["elements"] and not diagrams[1]["elements"]
    assert b"Unmapped" in base64.b64decode(diagrams[1]["image"].split(",")[1])
    assert "/test-process/view-one" in str(one)
    assert "/test-process/view-one" not in str(two)
    assert combined["url_path"] == system_dashboard([second, first], CATALOG)["url_path"]
    with pytest.raises(ValueError):
        system_dashboard([first, first], CATALOG)
    with pytest.raises(ValueError):
        system_dashboard([first, dict(second, archived=True)], CATALOG)


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t["id"])
def test_test_bench_is_isolated(template):
    inputs = {
        kind: {
            p["id"]: True if p["type"] == "boolean" else 1.0
            for p in CATALOG["blocks"][kind]["inputs"]
            if p["type"] in ("number", "boolean")
        }
        for kind in template["logic"]
    }
    record = {"id": "safety_unit", "name": "Safety unit", "template_id": template["id"]}
    sheet = template_sheet(CATALOG, record, inputs, "sim_safety")
    assert sheet["mode"] == "monitoring"
    assert sheet["name"].startswith("SIMULATION ONLY")
    logic_types = set(template["logic"])
    for block in sheet["blocks"]:
        assert block["type"] in logic_types | {"constant", "status_display"}
        if block["type"] == "status_display":
            assert block["params"]["ha_publish"] == "Off"
    sources = {b["id"] for b in sheet["blocks"]}
    assert all(
        w["from"]["block"] in sources and w["to"]["block"] in sources for w in sheet["wires"]
    )
