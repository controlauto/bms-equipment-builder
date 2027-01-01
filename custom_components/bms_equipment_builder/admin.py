"""Administrative commands used by MCP clients (and the panel), on top of the existing ones.

They reuse the integration's own validation: records are saved through ``Inventory.save`` (revision
check inside the inventory lock), dashboards are built by the same functions as the panel preview,
and nothing here commands equipment. No command starts timers or background polling: everything
runs only when it is called.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.components.frontend import async_panel_exists
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .model import template_by_id

OFFLINE = ("unavailable", "unknown")
WRITE_ROLES = ("command", "setpoint")

# Read-only commands, for clients that classify calls (for example an MCP bridge).
READ_COMMANDS = (
    "info",
    "catalog",
    "list",
    "export",
    "validate",
    "simulation_sheet",
    "import",
    "suggest",
    "dashboard_preview",
    "dashboard_plan",
    "systems",
    "system_preview",
    "template_sheet",
    "backup",
    "activity",
    "history",
    "ups_devices",
    "ups_code_preview",
    "points_schedule",
    "suggest_all",
    "monitoring_sheet",
    "report",
    "points_status",
    "diagnostics",
)
WRITE_COMMANDS = (
    "ups_code_apply",
    "save",
    "duplicate",
    "import_many",
    "system_save",
    "system_delete",
    "delete",
    "restore_revision",
    "patch",
    "verify_units",
    "capture_evidence",
)


def _inv(hass):
    from . import _inventory

    return _inventory(hass)


def point_status(point, binding, state):
    """Status of one template point: unmapped, missing, unavailable or ok (with zero flag)."""
    entity = (binding or {}).get("entity_id")
    out = {
        "tag": point["tag"],
        "label": point["label"],
        "role": point["role"],
        "kind": "command" if point["role"] in WRITE_ROLES else "feedback",
        "data_type": point["data_type"],
        "expected_unit": point["engineering_unit"],
        "entity_id": entity,
        "unit_verified": bool((binding or {}).get("unit_verified")),
    }
    if not entity:
        return {**out, "status": "unmapped", "value": None, "zero": False}
    if state is None:
        return {**out, "status": "missing", "value": None, "zero": False}
    value = state.state
    unit = state.attributes.get("unit_of_measurement")
    if value in OFFLINE:
        return {**out, "status": "unavailable", "value": value, "unit": unit, "zero": False}
    try:
        zero = float(value) == 0.0
    except (TypeError, ValueError):
        zero = False
    return {**out, "status": "ok", "value": value, "unit": unit, "zero": zero}


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/info"})
@websocket_api.require_admin
@callback
def ws_info(hass, connection, msg):
    """Version and the read/write classification of every command."""
    from .catalog import VERSION

    connection.send_result(
        msg["id"],
        {"version": VERSION, "read_commands": READ_COMMANDS, "write_commands": WRITE_COMMANDS},
    )


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/points_status", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@callback
def ws_points_status(hass, connection, msg):
    """Every template point of one equipment with its live status (read only)."""
    try:
        inv = _inv(hass)
        record = inv.get(msg["equipment_id"])
        template = template_by_id(inv.catalog, record["template_id"])
        points = []
        for point in template["points"]:
            binding = record["bindings"].get(point["tag"])
            entity = (binding or {}).get("entity_id")
            points.append(point_status(point, binding, hass.states.get(entity) if entity else None))
        counts = {}
        for p in points:
            counts[p["status"]] = counts.get(p["status"], 0) + 1
        connection.send_result(
            msg["id"],
            {
                "equipment_id": record["id"],
                "revision": record["revision"],
                "counts": counts,
                "points": points,
            },
        )
    except (ValueError, TypeError, KeyError) as exc:
        connection.send_error(msg["id"], "invalid", str(exc))


def evidence_snapshot(record, states):
    parts = []
    for tag, binding in record["bindings"].items():
        entity = binding.get("entity_id")
        state = states.get(entity) if entity else None
        if state is None:
            continue
        unit = state.attributes.get("unit_of_measurement")
        parts.append(f"{tag}={state.state}" + (f" {unit}" if unit else ""))
    if not parts:
        return ""
    stamp = dt_util.utcnow().strftime("%Y-%m-%d %H:%M")
    return (f"Live snapshot {stamp} UTC: " + "; ".join(parts))[:1990]


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/capture_evidence",
        vol.Required("equipment_id"): str,
        vol.Required("test_id"): str,
        vol.Required("expected_revision"): vol.All(int, vol.Range(min=1)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_evidence(hass, connection, msg):
    """Store a live snapshot of the bound points as checklist evidence (result unchanged)."""
    from . import _live_context, _user, apply_patch

    try:
        inv = _inv(hass)
        record = inv.get(msg["equipment_id"])
        template = template_by_id(inv.catalog, record["template_id"])
        if msg["test_id"] not in {t["id"] for t in template["tests"]}:
            raise ValueError("Unknown checklist test for this template")
        states = {
            b["entity_id"]: hass.states.get(b["entity_id"])
            for b in record["bindings"].values()
            if b.get("entity_id") and hass.states.get(b["entity_id"]) is not None
        }
        snapshot = evidence_snapshot(record, states)
        if not snapshot:
            raise ValueError("No bound point has a live value yet")
        merged = apply_patch(record, {"checks": {msg["test_id"]: {"evidence": snapshot}}})
        saved = await inv.save(merged, msg["expected_revision"])
        user = _user(connection)
        inv.record_event(
            f"evidence captured ({msg['test_id']})", saved["id"], user, saved["revision"]
        )
        inv.remember(saved, user)
        connection.send_result(
            msg["id"],
            {"evidence": snapshot, "record": inv.summary(saved, _live_context(hass, inv))},
        )
    except (ValueError, TypeError, KeyError) as exc:
        connection.send_error(msg["id"], "invalid", str(exc))


def _dashboard_exists(hass, url_path):
    data = hass.data.get("lovelace")
    dashboards = getattr(data, "dashboards", None)
    if dashboards is None and isinstance(data, dict):
        dashboards = data.get("dashboards")
    return async_panel_exists(hass, url_path) or url_path in (dashboards or {})


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/dashboard_plan",
        vol.Exclusive("equipment_id", "target"): str,
        vol.Exclusive("system", "target"): dict,
        vol.Optional("accepted"): vol.Any([str], {str: [str]}),
        vol.Optional("generic", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_dashboard_plan(hass, connection, msg):
    """What creating a dashboard would write, and whether the path already exists.

    Read only: the caller creates the dashboard (new paths only) with Home Assistant's own
    lovelace commands after confirmation; an existing path must never be overwritten.
    """
    from . import equipment_dashboard, system_dashboard

    try:
        inv = _inv(hass)
        if msg.get("equipment_id"):
            accepted = msg.get("accepted") or []
            if not isinstance(accepted, list):
                raise ValueError("accepted must be a list of point tags for one equipment")
            plan = await equipment_dashboard(
                hass, inv, msg["equipment_id"], accepted, msg["generic"]
            )
            first = "overview"
        elif msg.get("system"):
            accepted = msg.get("accepted") or {}
            if not isinstance(accepted, dict):
                raise ValueError("accepted must map equipment IDs to point tags")
            plan = await system_dashboard(hass, inv, msg["system"], accepted)
            first = "system"
        else:
            raise ValueError("Give equipment_id or system")
        exists = _dashboard_exists(hass, plan["url_path"])
        connection.send_result(
            msg["id"],
            {
                **plan,
                "exists": exists,
                "first_view": first,
                "create": None
                if exists
                else {
                    "url_path": plan["url_path"],
                    "title": plan["title"],
                    "icon": "mdi:sitemap" if first == "system" else "mdi:factory",
                    "show_in_sidebar": False,
                    "require_admin": True,
                    "mode": "storage",
                },
                "views": [v.get("path") for v in plan["config"]["views"]],
            },
        )
    except (ValueError, TypeError, KeyError) as exc:
        connection.send_error(msg["id"], "invalid", str(exc))


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/diagnostics"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_diagnostics(hass, connection, msg):
    """The integration's diagnostics (counts, findings, thresholds, performance when available)."""
    from .diagnostics import async_get_config_entry_diagnostics

    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "BMS Equipment Builder is not set up")
        return
    connection.send_result(msg["id"], await async_get_config_entry_diagnostics(hass, entries[0]))


COMMANDS = (ws_info, ws_points_status, ws_capture_evidence, ws_dashboard_plan, ws_diagnostics)
