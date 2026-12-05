"""Diagnostics download for BMS Equipment Builder.

Counts and health only: no equipment names, locations, notes, controller endpoints,
point bindings or user names, so the file is safe to attach to a public issue.
"""

from __future__ import annotations

from collections import Counter

from . import AUDIT_MAX, DOMAIN, MAX_EQUIPMENT, _live_context
from .catalog import VERSION
from .insights import OPTIONS, analyze, safety_coverage
from .model import template_by_id


async def async_get_config_entry_diagnostics(hass, entry):
    data = hass.data.get(DOMAIN) or {}
    inventory = data.get("inventory")
    if inventory is None:
        return {"version": VERSION, "loaded": False}
    items = list(inventory.items.values())
    ctx = _live_context(hass, inventory)
    states = ctx["states"]
    by_rule, by_severity, safety = Counter(), Counter(), Counter()
    for item in items:
        template = template_by_id(inventory.catalog, item["template_id"])
        for finding in analyze(item, template, states, ctx["limits"]):
            by_rule[finding["rule"]] += 1
            by_severity[finding["severity"]] += 1
        coverage = safety_coverage(item, template)
        safety["total"] += coverage["total"]
        safety["mapped"] += coverage["mapped"]
    return {
        "version": VERSION,
        "loaded": bool(data.get("active")),
        "performance": {
            "last_successful_refresh_ms": getattr(data.get("coordinator"), "last_refresh_ms", None),
            "unique_bound_entities": len(inventory.binding_index()[0]),
        },
        "thresholds": {
            key: (getattr(entry, "options", None) or {}).get(key, spec[0])
            for key, spec in OPTIONS.items()
        },
        "catalog": {
            "version": inventory.catalog.get("version"),
            "templates": len(inventory.catalog.get("templates", [])),
            "bas_blocks_version": inventory.catalog.get("bas_version"),
        },
        "inventory": {
            "count": len(items),
            "limit": MAX_EQUIPMENT,
            "archived": sum(1 for item in items if item.get("archived")),
            "by_lifecycle": dict(Counter(item.get("lifecycle", "draft") for item in items)),
            "by_template": dict(Counter(item.get("template_id") for item in items)),
            "by_protocol": dict(Counter(item.get("protocol") for item in items)),
        },
        "quarantine": [
            {"id": key, "reason": inventory.quarantine_reasons.get(key, "")}
            for key in sorted(inventory.quarantine)
        ],
        "insights": {
            "by_severity": dict(by_severity),
            "by_rule": dict(by_rule),
            "safety_points": dict(safety),
        },
        "history": {
            "equipment": len(inventory.history),
            "snapshots": sum(len(entries) for entries in inventory.history.values()),
        },
        "activity": {
            "retained": len(inventory.audit),
            "limit": AUDIT_MAX,
            "recent": [
                {k: event.get(k) for k in ("time", "action", "equipment_id", "revision")}
                for event in inventory.audit[-20:]
            ],
        },
    }
