"""Pure engineering model, read-only configuration generation and BAS simulations."""

from __future__ import annotations

import base64
import csv
import io
import json
import math
import re
import zipfile
from datetime import UTC, datetime
from html import escape

import yaml

from .catalog import PROTOCOLS

ID = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
ENTITY = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
MAX_RECORD_BYTES = 128_000


def _text(value, field, limit=160, required=False):
    if value is None:
        value = ""
    if (
        not isinstance(value, str)
        or len(value) > limit
        or any(ord(c) < 32 and c not in "\n\t" for c in value)
    ):
        raise ValueError(f"Invalid {field}")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} is required")
    return value


def _one_line(value, field, limit=160, required=False):
    value = _text(value, field, limit, required)
    if any(c in value for c in "\n\r\t"):
        raise ValueError(f"Invalid {field}")
    return value


def utc_now():
    return datetime.now(UTC).isoformat()


def template_by_id(catalog, template_id):
    template = next((t for t in catalog["templates"] if t["id"] == template_id), None)
    if template is None:
        raise ValueError("Unknown equipment template")
    return template


def clean_record(record, catalog):
    if not isinstance(record, dict):
        raise ValueError("Equipment record must be an object")
    if len(json.dumps(record, allow_nan=False).encode()) > MAX_RECORD_BYTES:
        raise ValueError("Equipment record exceeds the supported size")
    allowed = {
        "id",
        "name",
        "template_id",
        "location",
        "protocol",
        "controller",
        "notes",
        "bindings",
        "checks",
        "archived",
        "revision",
        "created",
        "updated",
        "schema_version",
        "project",
        "lifecycle",
        "dashboard_url",
        "monitor_entities",
        "trend_points",
        "alarm_reviews",
        "not_applicable",
        "output_overrides",
    }
    if set(record) - allowed:
        raise ValueError("Unexpected equipment fields")
    if record.get("project", "HA-BMS") != "HA-BMS" or record.get("schema_version", 1) != 1:
        raise ValueError("Unsupported equipment project or schema")
    equipment_id = record.get("id", "")
    if not isinstance(equipment_id, str) or not ID.fullmatch(equipment_id):
        raise ValueError("Equipment ID: 2–48 lowercase letters, digits and underscores")
    template = template_by_id(catalog, record.get("template_id"))
    protocol = record.get("protocol", "unassigned")
    if protocol not in PROTOCOLS:
        raise ValueError("Unsupported protocol")
    controller = record.get("controller", {})
    if not isinstance(controller, dict) or set(controller) - {"model", "reference", "endpoint"}:
        raise ValueError("Invalid controller metadata")
    bindings = record.get("bindings", {})
    if not isinstance(bindings, dict):
        raise ValueError("Invalid point bindings")
    points = {p["tag"]: p for p in template["points"]}
    if set(bindings) - set(points):
        raise ValueError("Binding references a point outside the template")
    normalized = {}
    for tag, binding in bindings.items():
        if not isinstance(binding, dict) or set(binding) - {
            "protocol",
            "entity_id",
            "settings",
            "unit_verified",
            "notes",
        }:
            raise ValueError(f"Invalid binding for {tag}")
        point_protocol = binding.get("protocol", protocol)
        if point_protocol not in PROTOCOLS:
            raise ValueError(f"Unsupported protocol for {tag}")
        entity_id = _one_line(binding.get("entity_id"), "entity ID", 160)
        if entity_id and not ENTITY.fullmatch(entity_id):
            raise ValueError(f"Invalid Home Assistant entity ID for {tag}")
        settings = binding.get("settings", {})
        if not isinstance(settings, dict) or set(settings) - set(
            PROTOCOLS[point_protocol]["fields"]
        ):
            raise ValueError(f"Invalid protocol mapping fields for {tag}")
        values = {k: _one_line(v, k, 300) for k, v in settings.items()}
        verified = binding.get("unit_verified", False)
        if not isinstance(verified, bool):
            raise ValueError(f"Invalid unit verification for {tag}")
        normalized[tag] = {
            "protocol": point_protocol,
            "entity_id": entity_id,
            "settings": values,
            "unit_verified": verified,
            "notes": _text(binding.get("notes"), "point notes", 1000),
        }
    checks = record.get("checks", {})
    test_ids = {t["id"] for t in template["tests"]}
    if not isinstance(checks, dict) or set(checks) - test_ids:
        raise ValueError("Invalid commissioning checklist")
    results = {}
    for key, value in checks.items():
        if (
            not isinstance(value, dict)
            or set(value) - {"result", "evidence"}
            or value.get("result", "pending") not in ("pending", "pass", "fail")
        ):
            raise ValueError("Invalid commissioning result")
        evidence = _text(value.get("evidence"), "test evidence", 2000)
        if value.get("result") in ("pass", "fail") and not evidence:
            raise ValueError("Commissioning test result requires evidence")
        results[key] = {"result": value.get("result", "pending"), "evidence": evidence}
    archived = record.get("archived", False)
    if not isinstance(archived, bool):
        raise ValueError("Invalid archived status")
    name = _one_line(record.get("name"), "equipment name", 120, True)
    if any(x in name for x in ("{{", "{%", "{#")):
        raise ValueError("Equipment name cannot contain template expressions")
    lifecycle = record.get("lifecycle", "draft")
    if lifecycle not in ("draft", "existing"):
        raise ValueError("Invalid equipment lifecycle")
    dashboard_url = _one_line(record.get("dashboard_url"), "dashboard URL", 250)
    if dashboard_url and not re.fullmatch(r"/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", dashboard_url):
        raise ValueError("Only local dashboard paths are supported")
    monitor = record.get("monitor_entities", [])
    if not isinstance(monitor, list) or len(monitor) > 150:
        raise ValueError("Invalid monitoring list")
    seen, monitored = set(), []
    for entry in monitor:
        if not isinstance(entry, dict) or set(entry) - {"entity_id", "label", "category"}:
            raise ValueError("Invalid monitoring entry")
        eid = _one_line(entry.get("entity_id"), "monitor entity", 160, True)
        if not ENTITY.fullmatch(eid) or eid in seen:
            raise ValueError("Invalid or duplicate monitoring entity")
        seen.add(eid)
        category = entry.get("category", "point")
        if category not in ("point", "alarm", "status", "setting"):
            raise ValueError("Invalid monitoring category")
        monitored.append(
            {
                "entity_id": eid,
                "label": _one_line(entry.get("label"), "monitor label", 200),
                "category": category,
            }
        )
    trend_points = record.get("trend_points", [])
    if (
        not isinstance(trend_points, list)
        or any(
            not isinstance(t, str)
            or t not in template["trends"]
            or not normalized.get(t, {}).get("entity_id")
            for t in trend_points
        )
        or len(set(trend_points)) != len(trend_points)
    ):
        raise ValueError("Invalid reviewed trend points")
    alarm_reviews = record.get("alarm_reviews", {})
    if not isinstance(alarm_reviews, dict) or set(alarm_reviews) - set(points):
        raise ValueError("Invalid alarm review")
    alarms = {}
    for tag, rule in alarm_reviews.items():
        if (
            not isinstance(rule, dict)
            or set(rule) != {"low", "high"}
            or points[tag]["data_type"] != "analog"
            or not normalized.get(tag, {}).get("unit_verified")
            or not normalized[tag]["entity_id"]
        ):
            raise ValueError("Alarm review requires a unit-reviewed analog signal")
        lo, hi = rule["low"], rule["high"]
        for value in (lo, hi):
            if value is not None:
                _numeric(value, "alarm threshold")
        if lo is None and hi is None or lo is not None and hi is not None and lo >= hi:
            raise ValueError("Invalid alarm thresholds")
        alarms[tag] = {"low": lo, "high": hi}
    not_applicable = _not_applicable(record.get("not_applicable"), template, normalized)
    output_overrides = _output_overrides(record.get("output_overrides"))
    return {
        "output_overrides": output_overrides,
        "not_applicable": not_applicable,
        "trend_points": trend_points,
        "alarm_reviews": alarms,
        "lifecycle": lifecycle,
        "dashboard_url": dashboard_url,
        "monitor_entities": monitored,
        "schema_version": 1,
        "project": "HA-BMS",
        "id": equipment_id,
        "name": name,
        "template_id": template["id"],
        "location": _one_line(record.get("location"), "location", 120),
        "protocol": protocol,
        "controller": {
            k: _one_line(controller.get(k), k, 200) for k in ("model", "reference", "endpoint")
        },
        "notes": _text(record.get("notes"), "equipment notes", 4000),
        "bindings": normalized,
        "checks": results,
        "archived": archived,
    }


SVG_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]{0,79}")


def _output_overrides(value):
    """Confirmed links of a BAS Wire Sheet output Auto/Manual sensor to the drawing entities
    that show that output: [{mode_entity, entities}]."""
    value = value or []
    if not isinstance(value, list) or len(value) > 64:
        raise ValueError("Invalid output overrides")
    out, seen = [], set()
    for link in value:
        if not isinstance(link, dict) or set(link) - {
            "mode_entity",
            "entities",
            "elements",
            "feedback",
            "off",
            "reason",
        }:
            raise ValueError("Invalid output override link")
        mode = link.get("mode_entity")
        if (
            not isinstance(mode, str)
            or not mode.startswith("sensor.")
            or not ENTITY.fullmatch(mode)
            or mode in seen
        ):
            raise ValueError("Output override: invalid or duplicate Auto/Manual sensor")
        if link.get("off") is not None:
            # no override for this output (e.g. Home Assistant itself writes it, so a Manual in
            # the controller would not hold): the engineer says why
            if link["off"] is not True or set(link) - {"mode_entity", "off", "reason"}:
                raise ValueError(
                    "Output override: an excluded output takes only off: true and a reason"
                )
            seen.add(mode)
            out.append(
                {
                    "mode_entity": mode,
                    "off": True,
                    "reason": _one_line(link.get("reason"), "exclusion reason", 200, required=True),
                }
            )
            continue
        entities = link.get("entities")
        if (
            not isinstance(entities, list)
            or not 1 <= len(entities) <= 8
            or any(not isinstance(e, str) or not ENTITY.fullmatch(e) for e in entities)
            or len(set(entities)) != len(entities)
        ):
            raise ValueError("Output override: 1 to 8 distinct drawing entities")
        elements = link.get("elements")
        if elements is not None and (
            not isinstance(elements, list)
            or not 1 <= len(elements) <= 20
            or any(not isinstance(e, str) or not SVG_ID.fullmatch(e) for e in elements)
        ):
            raise ValueError("Output override: 1 to 20 drawing element IDs")
        feedback = link.get("feedback")
        if feedback is not None and (
            not isinstance(feedback, list) or any(e not in entities for e in feedback)
        ):
            raise ValueError("Output override: feedback must list some of the link's entities")
        seen.add(mode)
        item = {"mode_entity": mode, "entities": list(entities)}
        if elements:
            item["elements"] = list(dict.fromkeys(elements))
        if feedback is not None:
            item["feedback"] = list(dict.fromkeys(feedback))
        out.append(item)
    return out


def _not_applicable(value, template, bindings):
    """{tag: reason} for points the equipment does not have (no return fan, no VFD…).

    The engineer states a reason for each; such points leave the coverage totals instead of
    counting as missing. A point cannot be both mapped and not applicable."""
    if value in (None, {}):
        return {}
    if not isinstance(value, dict) or len(value) > 64:
        raise ValueError("Invalid not-applicable list")
    tags = {p["tag"] for p in template["points"]}
    result = {}
    for tag, reason in value.items():
        if tag not in tags:
            raise ValueError(f"Not-applicable point {tag} is not in the template")
        binding = bindings.get(tag) or {}
        if binding.get("entity_id") or any((binding.get("settings") or {}).values()):
            raise ValueError(f"Point {tag} has a source and cannot be marked not applicable")
        reason = _one_line(reason, f"reason for {tag}", 200, True)
        if len(reason) < 3:
            raise ValueError(f"Give a reason why {tag} does not apply")
        result[tag] = reason
    return result


STALE_SECONDS = 3600
# Points that are legitimately shared by several equipment records (one building sensor).
SHARED_TAGS = frozenset({"OAT"})
OFFLINE_STATES = ("unavailable", "unknown")


def normalize_unit(value):
    return str(value or "").strip().lower().replace("₂", "2").replace(" ", "")


def _minutes(seconds):
    return f"{int(seconds // 60)} min"


def live_checks(record, template, states=None, shared=None, stale_s=STALE_SECONDS):
    """Live point health, unit comparison and duplicate bindings.

    states: {entity_id: {"state", "unit", "age"[, "silent", "silent_scope"]}} for bound entities
    that exist. "silent" (seconds the source has been quiet; None = cannot tell) drives the
    stale check when present, so a steady value from a live device is not stale.
    shared: {entity_id: [(equipment_id, tag), ...]} over active saved records.
    """
    states = states or {}
    shared = shared or {}
    issues, unit_matches = [], []
    health = {"online": 0, "offline": 0, "stale": 0}
    seen = {}
    for point in template["points"]:
        tag = point["tag"]
        entity = record["bindings"].get(tag, {}).get("entity_id")
        if not entity:
            continue
        if entity in seen:
            issues.append(
                {
                    "point": tag,
                    "status": "review",
                    "message": f"Same entity is also bound to {seen[entity]} in this equipment",
                }
            )
        seen.setdefault(entity, tag)
        others = [
            f"{eq}/{other_tag}"
            for eq, other_tag in shared.get(entity, [])
            if eq != record["id"] and (other_tag != tag or tag not in SHARED_TAGS)
        ]
        if others:
            issues.append(
                {
                    "point": tag,
                    "status": "review",
                    "message": "Entity is also bound to " + ", ".join(sorted(others)[:5]),
                }
            )
        live = states.get(entity)
        if live is None:
            continue
        if live["state"] in OFFLINE_STATES:
            health["offline"] += 1
            issues.append(
                {"point": tag, "status": "offline", "message": f"Entity is {live['state']}"}
            )
            continue
        silent = live.get("silent", live.get("age"))
        if (
            point["data_type"] == "analog"
            and point["role"] not in ("setpoint", "command")
            and silent is not None
            and silent > stale_s
        ):
            health["stale"] += 1
            if live.get("silent_scope") == "device":
                message = (
                    "No update from its device for " + _minutes(silent)
                    if silent != float("inf")
                    else "Its device has no live entity"
                )
            else:
                message = "No update for " + _minutes(silent)
            issues.append({"point": tag, "status": "stale", "message": message})
        else:
            health["online"] += 1
        expected = point["engineering_unit"]
        if expected and live.get("unit") is None and point["data_type"] == "analog":
            issues.append(
                {
                    "point": tag,
                    "status": "review",
                    "message": f"Entity reports no unit; template expects {expected}",
                }
            )
        elif expected and live.get("unit") is not None:
            if normalize_unit(live["unit"]) == normalize_unit(expected):
                unit_matches.append(tag)
            else:
                issues.append(
                    {
                        "point": tag,
                        "status": "review",
                        "message": f"Entity reports {live['unit']}; template expects {expected}",
                    }
                )
    return {"issues": issues, "health": health, "unit_matches": unit_matches}


def readiness(record, template, entities=None, states=None, shared=None, stale_s=STALE_SECONDS):
    mapped = 0
    known = 0
    issues = []
    not_applicable = record.get("not_applicable") or {}
    for point in template["points"]:
        tag = point["tag"]
        if tag in not_applicable:
            continue
        binding = record["bindings"].get(tag, {})
        entity = binding.get("entity_id")
        fields = binding.get("settings", {})
        has_binding = bool(entity or any(fields.values()))
        mapped += int(has_binding)
        if not has_binding:
            issues.append({"point": tag, "status": "unbound", "message": "No source assigned"})
        elif entity and entities is not None and entity not in entities:
            issues.append(
                {
                    "point": tag,
                    "status": "review",
                    "message": "Assigned entity is not present in Home Assistant",
                }
            )
        elif entity:
            known += 1
        if has_binding and point["engineering_unit"] and not binding.get("unit_verified"):
            issues.append(
                {"point": tag, "status": "review", "message": "Engineering units not verified"}
            )
        if fields and any(fields.values()):
            protocol = binding.get("protocol")
            required = {
                "bacnet_ip": ("device_instance", "object_type", "object_instance"),
                "modbus_tcp": ("unit_id", "function_code", "register_address", "data_type"),
                "modbus_rtu": ("unit_id", "function_code", "register_address", "data_type"),
                "mqtt": ("topic",),
                "esphome": ("device_name", "point_name"),
                "snmp": ("oid",),
                "bas_wiresheet": ("sheet_id", "block_id", "port"),
            }.get(protocol, ())
            missing = [key for key in required if not fields.get(key)]
            if missing:
                issues.append(
                    {
                        "point": tag,
                        "status": "review",
                        "message": "Missing protocol fields: " + ", ".join(missing),
                    }
                )
            bounds = {
                "device_instance": (0, 4194302),
                "object_instance": (0, 4194303),
                "unit_id": (0, 255),
                "register_address": (0, 65535),
                "qos": (0, 2),
            }
            for key, (low, high) in bounds.items():
                value = fields.get(key, "")
                if value and (not value.isdigit() or not low <= int(value) <= high):
                    issues.append(
                        {
                            "point": tag,
                            "status": "review",
                            "message": f"{key} outside documented mapping range",
                        }
                    )
            if (
                protocol in ("modbus_tcp", "modbus_rtu")
                and fields.get("function_code")
                and fields["function_code"] not in ("1", "2", "3", "4", "01", "02", "03", "04")
            ):
                issues.append(
                    {
                        "point": tag,
                        "status": "review",
                        "message": "Review Modbus function; only read mappings are intended",
                    }
                )
            if (
                protocol == "snmp"
                and fields.get("oid")
                and not re.fullmatch(r"\.?[0-9]+(?:\.[0-9]+)+", fields["oid"])
            ):
                issues.append(
                    {
                        "point": tag,
                        "status": "review",
                        "message": "SNMP OID must be numeric dotted notation",
                    }
                )
    live = live_checks(record, template, states, shared, stale_s)
    issues.extend(live["issues"])
    passed = sum(
        record.get("checks", {}).get(t["id"], {}).get("result") == "pass" for t in template["tests"]
    )
    return {
        "health": live["health"],
        "unit_matches": live["unit_matches"],
        "mapped": mapped,
        "total": len(template["points"]) - len(not_applicable),
        "not_applicable": len(not_applicable),
        "known_entities": known,
        "tests_passed": passed,
        "tests_total": len(template["tests"]),
        "status": "Archived"
        if record["archived"]
        else "Existing · review"
        if record.get("lifecycle") == "existing"
        else "Commissioning pending"
        if mapped
        else "Unbound",
        "issues": issues,
        "field_deployment": False,
    }


def clone_record(record, new_id, new_name, catalog):
    clone = {
        **record,
        "id": new_id,
        "name": new_name,
        "location": "",
        "protocol": "unassigned",
        "controller": {},
        "bindings": {},
        "checks": {},
        "not_applicable": {},
        "archived": False,
        "monitor_entities": [],
        "dashboard_url": "",
        "lifecycle": "draft",
        "notes": "",
        "trend_points": [],
        "alarm_reviews": {},
    }
    return clean_record(clone, catalog)


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _yaml(obj):
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, default_flow_style=False)


def _svg(record, template):
    width = 1120
    stages = template["diagram"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 260" role="img">',
        '<rect width="1120" height="260" rx="14" fill="#101923"/>',
        "<style>text{font-family:system-ui,sans-serif;fill:#edf4f8}"
        ".sub{fill:#9db2c0;font-size:14px}"
        ".stage{fill:#dbe9ed;font-size:15px;font-weight:600}</style>",
        f'<text x="25" y="34" font-size="23" font-weight="700">{escape(record["name"])}</text>',
        '<text x="25" y="58" class="sub">Engineering schematic · commissioning pending</text>',
    ]
    for i, label in enumerate(stages):
        x = 25 + 218 * i
        if i:
            parts.append(
                f'<path d="M {x - 28} 143 L {x - 5} 143" stroke="#46bba8" '
                f'stroke-width="3" fill="none"/><path d="M {x - 12} 136 L '
                f'{x - 5} 143 L {x - 12} 150" stroke="#46bba8" fill="none" '
                'stroke-width="2"/>'
            )
        parts.append(
            f'<rect x="{x}" y="100" width="190" height="86" rx="9" '
            'fill="#1c2c3a" stroke="#476170"/>'
        )
        parts.append(
            f'<text x="{x + 95}" y="148" text-anchor="middle" class="stage">{escape(label)}</text>'
        )
    parts.append(
        '<text x="25" y="228" class="sub">Point bindings and safety limits are '
        "defined in the engineering point map.</text></svg>"
    )
    return "".join(parts)


def _package(record, template):
    # Read-only mirrors are generated only for explicitly assigned, unit-reviewed entities.
    sensors, binaries = [], []
    for p in template["points"]:
        b = record["bindings"].get(p["tag"], {})
        entity = b.get("entity_id")
        if not entity or not b.get("unit_verified"):
            continue
        uid = f"bms_{record['id']}_{p['tag'].lower()}"
        base = {"name": f"{record['name']} {p['label']}", "unique_id": uid}
        if p["data_type"] == "analog":
            base["availability"] = "{{ is_number(states('" + entity + "')) }}"
            base["state"] = "{{ states('" + entity + "') | float(default=none) }}"
            if p["engineering_unit"]:
                base["unit_of_measurement"] = p["engineering_unit"]
            sensors.append(base)
        elif p["data_type"] == "binary" and entity.split(".")[0] in (
            "binary_sensor",
            "switch",
            "input_boolean",
        ):
            base["availability"] = "{{ states('" + entity + "') in ['on','off'] }}"
            base["state"] = "{{ is_state('" + entity + "', 'on') }}"
            binaries.append(base)
        elif p["data_type"] == "enumerated":
            base["availability"] = "{{ has_value('" + entity + "') }}"
            base["state"] = "{{ states('" + entity + "') }}"
            sensors.append(base)
    data = {}
    if sensors or binaries:
        data["template"] = [
            {
                **({"sensor": sensors} if sensors else {}),
                **({"binary_sensor": binaries} if binaries else {}),
            }
        ]
    else:
        data["homeassistant"] = {"customize": {}}
    return (
        "# Engineering export. Review bindings and enable packages locally when "
        "approved. No control services or automations.\n" + _yaml(data)
    )


def _dashboard(record, template):
    rows = ["| Point | Value / mapping |", "|---|---|"]
    for p in template["points"]:
        entity = record["bindings"].get(p["tag"], {}).get("entity_id")
        value = "{{ states('" + entity + "') }}" if entity else "Unbound"
        rows.append(f"| {p['label']} | {value} |")
    return {
        "title": record["name"],
        "views": [
            {
                "title": record["name"],
                "path": record["id"],
                "icon": "mdi:factory",
                "cards": [
                    {
                        "type": "markdown",
                        "content": "## "
                        + record["name"].replace("{", "&#123;").replace("}", "&#125;")
                        + "\nEngineering reference · commissioning pending",
                    },
                    {
                        "type": "picture",
                        "image": f"/local/bms/svg/{record['id']}.svg",
                        "tap_action": {"action": "none"},
                        "hold_action": {"action": "none"},
                    },
                    {"type": "markdown", "content": "\n".join(rows)},
                    {
                        "type": "markdown",
                        "content": "## Sequence of operation\n" + template["sequence"],
                    },
                ],
            }
        ],
    }


def export_bundle(record, template):
    equipment_id = record["id"]
    points = [
        {
            **p,
            "binding": record["bindings"].get(p["tag"]),
            "live_value": None,
            "write_enabled": False,
        }
        for p in template["points"]
    ]
    alarm_plan = []
    for p in template["points"]:
        conditions = ["unavailable"]
        if p["data_type"] == "analog":
            conditions.append("range_review")
        if p["role"] == "safety_feedback":
            conditions.append("safety_status_review")
        for condition in conditions:
            alarm_plan.append(
                {
                    "point": p["tag"],
                    "condition": condition,
                    "enabled": False,
                    "threshold": record.get("alarm_reviews", {}).get(p["tag"])
                    if condition == "range_review"
                    else None,
                    "delay_seconds": None,
                    "severity": None,
                    "entity_id": record["bindings"].get(p["tag"], {}).get("entity_id") or None,
                }
            )
    point_tags = {p["tag"] for p in template["points"]}
    for command in point_tags:
        if command.endswith("_CMD") and command[:-4] + "_PROOF" in point_tags:
            alarm_plan.append(
                {
                    "point": command,
                    "comparison_point": command[:-4] + "_PROOF",
                    "condition": "command_proof_mismatch",
                    "enabled": False,
                    "delay_seconds": None,
                    "severity": None,
                    "entity_id": record["bindings"].get(command, {}).get("entity_id") or None,
                }
            )
    trend_plan = [
        {
            "point": p["tag"],
            "unit": p["engineering_unit"],
            "enabled": False,
            "entity_id": record["bindings"].get(p["tag"], {}).get("entity_id") or None,
            "interval_seconds": None,
            "reviewed_for_dashboard": p["tag"] in record.get("trend_points", []),
        }
        for p in template["points"]
        if p["tag"] in template["trends"]
    ]
    checks = [
        {
            "id": t["id"],
            "description": t["description"],
            **record.get("checks", {}).get(t["id"], {"result": "pending", "evidence": ""}),
        }
        for t in template["tests"]
    ]
    files = {
        f"bms/equipment/{equipment_id}.json": _json(record),
        f"bms/point_maps/{equipment_id}.json": _json(
            {"project": "HA-BMS", "equipment": equipment_id, "points": points}
        ),
        f"bms/soo/{equipment_id}.md": (
            f"# {record['name']} — Sequence of "
            f"Operation\n\n{template['sequence']}\n\nReview independent safeties "
            "and all parameters before commissioning.\n"
        ),
        f"bms/soo/{equipment_id}-logic-plan.json": _json(
            {
                "schema": "bms-logic-plan/1",
                "equipment": equipment_id,
                "blocks": [{"type": b, "bindings": None} for b in template["logic"]],
                "deployment": "disabled",
            }
        ),
        f"bms/commissioning/{equipment_id}.json": _json(
            {"equipment": equipment_id, "approved_for_deployment": False, "tests": checks}
        ),
        f"bms/commissioning/{equipment_id}-alarms-trends.json": _json(
            {"alarms": alarm_plan, "trends": trend_plan}
        ),
        f"packages/bms/{equipment_id}.yaml": _package(record, template),
        f"dashboards/bms/{equipment_id}.yaml": _yaml(_dashboard(record, template)),
        f"www/bms/svg/{equipment_id}.svg": _svg(record, template),
        "README.md": (
            "# BMS engineering bundle\nExtract to a review workspace. Inspect "
            "each mapping before copying reviewed files to the HA configuration "
            "root. Packages contain only optional read-only mirrors. "
            "Alarm/trend plans are disabled references. BAS simulation sheets "
            "are generated separately in the Builder. No device discovery, "
            "credentials, active control or automatic deployment is included.\n"
        ),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content.encode("utf-8"))
    return {
        "filename": f"{equipment_id}-bms-engineering.zip",
        "content": base64.b64encode(buffer.getvalue()).decode(),
        "files": list(files),
    }


def _numeric(value, field):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or abs(value) > 1e9
    ):
        raise ValueError(f"Invalid synthetic number: {field}")
    return value


def simulation_sheet(catalog, block_type, inputs, params, sheet_id):
    if block_type not in catalog["blocks"] or block_type in ("constant", "status_display"):
        raise ValueError("Unsupported simulation block")
    if not isinstance(sheet_id, str) or not re.fullmatch(r"sim_[a-z0-9_]{1,60}", sheet_id):
        raise ValueError("Invalid simulation sheet ID")
    block = catalog["blocks"][block_type]
    if (
        not isinstance(inputs, dict)
        or not isinstance(params, dict)
        or set(inputs) - {p["id"] for p in block["inputs"]}
        or set(params) - {p["id"] for p in block["params"]}
    ):
        raise ValueError("Unexpected simulation input or parameter")
    values = {}
    blocks, wires = [], []
    for i, port in enumerate(block["inputs"]):
        key = port["id"]
        if key not in inputs or inputs[key] is None:
            if port.get("required"):
                raise ValueError(f"Synthetic input required: {port['label']}")
            continue
        val = inputs[key]
        kind = port["type"]
        if kind == "number":
            val = _numeric(val, key)
        elif kind == "boolean":
            if not isinstance(val, bool):
                raise ValueError(f"Expected boolean: {key}")
        else:
            raise ValueError(
                "This port requires a live sample and is not supported in the isolated simulator"
            )
        source = f"input_{key}"
        blocks.append(
            {
                "id": source,
                "type": "constant",
                "position": {"x": 40, "y": 40 + 105 * i},
                "params": {"value_type": kind, "value": val, "unit": ""},
            }
        )
        wires.append(
            {
                "id": f"w_in_{key}",
                "from": {"block": source, "port": "value"},
                "to": {"block": "logic", "port": key},
            }
        )
    for p in block["params"]:
        key = p["id"]
        val = params.get(key, p.get("default"))
        kind = p.get("kind")
        if kind == "number":
            if val is None:
                raise ValueError(f"Parameter requires a value: {key}")
            val = _numeric(val, key)
            if val < p.get("min", -1e9) or val > p.get("max", 1e9):
                raise ValueError(f"Parameter out of range: {key}")
        elif kind in ("select", "enum"):
            allowed = p.get("options", [])
            choices = [o.get("value") if isinstance(o, dict) else o for o in allowed]
            if choices and val not in choices:
                raise ValueError(f"Invalid parameter: {key}")
        elif isinstance(val, str):
            val = _one_line(val, key, 200)
        elif val is not None and not isinstance(val, (bool, int, float)):
            raise ValueError(f"Invalid parameter: {key}")
        values[key] = val
    blocks.append(
        {"id": "logic", "type": block_type, "position": {"x": 340, "y": 90}, "params": values}
    )
    for i, port in enumerate(block["outputs"]):
        key = port["id"]
        dest = f"display_{key}"
        blocks.append(
            {
                "id": dest,
                "type": "status_display",
                "position": {"x": 655, "y": 40 + 105 * i},
                "params": {
                    "label": port["label"] + " (simulation)",
                    "ha_publish": "Off",
                    "ha_unit": "",
                },
            }
        )
        wires.append(
            {
                "id": f"w_out_{key}",
                "from": {"block": "logic", "port": key},
                "to": {"block": dest, "port": "in"},
            }
        )
    return {
        "schema": "bas-wiresheet/1",
        "id": sheet_id,
        "name": "SIMULATION ONLY — " + block["label"],
        "mode": "monitoring",
        "blocks": blocks,
        "wires": wires,
    }


SCHEDULE_COLUMNS = (
    "equipment_id",
    "equipment_name",
    "location",
    "template",
    "tag",
    "label",
    "data_type",
    "role",
    "expected_unit",
    "protocol",
    "entity_id",
    "live_state",
    "live_unit",
    "unit_verified",
    "point_status",
)


NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _cell(value):
    """Plain-text CSV cell; neutralise spreadsheet formulas (CSV injection).

    Plain numbers such as -40 or +12.5 are left as numbers; anything else that starts
    with a formula character is prefixed with an apostrophe.
    """
    text = "" if value is None else str(value)
    if NUMBER.fullmatch(text):
        return text
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def points_schedule(items, catalog, states, shared=None, stale_s=STALE_SECONDS):
    """One row per template point of every active equipment record, as CSV text."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(SCHEDULE_COLUMNS)
    for record in sorted(items, key=lambda r: r["id"]):
        if record["archived"]:
            continue
        template = template_by_id(catalog, record["template_id"])
        result = readiness(record, template, set(states), states, shared, stale_s)
        status = {}
        for issue in result["issues"]:
            status.setdefault(issue["point"], []).append(issue["message"])
        for point in template["points"]:
            binding = record["bindings"].get(point["tag"], {})
            entity = binding.get("entity_id", "")
            live = states.get(entity, {}) if entity else {}
            row = (
                record["id"],
                record["name"],
                record["location"],
                template["name"],
                point["tag"],
                point["label"],
                point["data_type"],
                point["role"],
                point["engineering_unit"] or "",
                binding.get("protocol", record["protocol"]) if binding else record["protocol"],
                entity,
                live.get("state", ""),
                live.get("unit") or "",
                "yes" if binding.get("unit_verified") else "no",
                "; ".join(status.get(point["tag"], ["OK"])),
            )
            writer.writerow([_cell(value) for value in row])
    return buffer.getvalue()


def import_equipment(content, kind, catalog):
    """Read one equipment JSON from the selected file; never extract or execute it."""
    if not isinstance(content, str) or len(content) > 4_000_000:
        raise ValueError("Import file exceeds the supported size")
    raw = base64.b64decode(content, validate=True)
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = [
                item
                for item in archive.infolist()
                if re.fullmatch(r"bms/equipment/[a-z][a-z0-9_]{1,47}\.json", item.filename)
            ]
            if len(entries) != 1 or entries[0].file_size > MAX_RECORD_BYTES:
                raise ValueError("Bundle must contain exactly one supported equipment record")
            raw = archive.read(entries[0])
    elif kind != "json":
        raise ValueError("Select an equipment JSON or engineering ZIP")
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError("Equipment record exceeds the supported size")
    imported = json.loads(raw.decode("utf-8-sig"))
    if isinstance(imported, dict) and imported.get("project", "HA-BMS") != "HA-BMS":
        imported = {
            **imported,
            "project": "HA-BMS",
            "location": "",
            "protocol": "unassigned",
            "controller": {},
            "bindings": {},
            "checks": {},
            "monitor_entities": [],
            "dashboard_url": "",
            "lifecycle": "draft",
            "notes": "",
            "trend_points": [],
            "alarm_reviews": {},
        }
    record = clean_record(imported, catalog)
    # Imported records are a review draft with no operational approval.
    record["archived"] = False
    return record
