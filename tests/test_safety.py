"""Guardrails: generated artefacts must never carry control, services or deployment."""

import io
import json
import zipfile
import base64

import pytest
import yaml

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import clean_record, export_bundle
from custom_components.bms_equipment_builder.wizard import dashboard_config, template_sheet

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
    cards = [c for view in config["views"] for c in view["cards"]]
    assert {c["type"] for c in cards} <= {"markdown", "history-graph"}
    assert not FORBIDDEN_KEYS & set(keys(config))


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
