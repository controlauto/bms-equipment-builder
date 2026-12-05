"""Diagnostics download for BMS Equipment Builder.

Counts and health only: no equipment names, locations, notes, controller endpoints,
point bindings or user names, so the file is safe to attach to a public issue.
"""

from __future__ import annotations

from collections import Counter

from . import AUDIT_MAX, DOMAIN, MAX_EQUIPMENT
from .catalog import VERSION


async def async_get_config_entry_diagnostics(hass, entry):
    data = hass.data.get(DOMAIN) or {}
    inventory = data.get("inventory")
    if inventory is None:
        return {"version": VERSION, "loaded": False}
    items = list(inventory.items.values())
    return {
        "version": VERSION,
        "loaded": bool(data.get("active")),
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
