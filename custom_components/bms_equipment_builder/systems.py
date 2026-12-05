"""Systems: an ordered group of saved equipment and the connections an administrator confirmed.

Kept in their own store (``bms_equipment_builder.systems``) so equipment records keep their
schema and revisions. A connection is never inferred: it exists only when the administrator
picked both ports and confirmed it, and the two ports must carry the same medium, one out and
one in. Until then the equipment is shown grouped.
"""

from __future__ import annotations

import re

from .model import template_by_id
from .pid import CONNECTION_MEDIA, ports

SYSTEM_ID = re.compile(r"[a-z][a-z0-9_]{1,47}")
MAX_MEMBERS = 12
MAX_CONNECTIONS = 40


def _text(value, field, limit=80):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\n" in value:
        raise ValueError(f"Invalid {field}")
    return value.strip()


def clean_system(system, items, catalog):
    """Validated copy of a system; raises ValueError with an operator-readable reason."""
    if not isinstance(system, dict):
        raise ValueError("Invalid system")
    unknown = set(system) - {"id", "name", "members", "connections", "revision", "updated"}
    if unknown:
        raise ValueError("Unexpected system fields: " + ", ".join(sorted(unknown)))
    sid = system.get("id")
    if not isinstance(sid, str) or not SYSTEM_ID.fullmatch(sid):
        raise ValueError("System ID must be lowercase letters, digits or _ (2-48)")
    name = _text(system.get("name"), "system name")
    members = system.get("members")
    if not isinstance(members, list) or not 2 <= len(members) <= MAX_MEMBERS:
        raise ValueError(f"Select between 2 and {MAX_MEMBERS} equipment")
    if len(set(members)) != len(members):
        raise ValueError("Each equipment can appear only once")
    port_map = {}
    for eid in members:
        record = items.get(eid) if isinstance(eid, str) else None
        if record is None or record.get("archived"):
            raise ValueError(f"Equipment not found or archived: {eid}")
        template = template_by_id(catalog, record["template_id"])
        port_map[eid] = {p["id"]: p for p in ports(template)}
    connections = system.get("connections") or []
    if not isinstance(connections, list) or len(connections) > MAX_CONNECTIONS:
        raise ValueError("Invalid connections")
    cleaned, seen = [], set()
    for conn in connections:
        if not isinstance(conn, dict) or set(conn) - {"from", "to", "medium", "confirmed"}:
            raise ValueError("Invalid connection")
        if conn.get("confirmed") is not True:
            raise ValueError("Every connection must be confirmed explicitly")
        ends = []
        for side in ("from", "to"):
            end = conn.get(side)
            if not isinstance(end, dict) or set(end) != {"equipment", "port"}:
                raise ValueError("Invalid connection end")
            eid, port_id = end["equipment"], end["port"]
            if eid not in port_map:
                raise ValueError(f"Connection uses equipment outside the system: {eid}")
            port = port_map[eid].get(port_id)
            if port is None:
                raise ValueError(f"{eid} has no port {port_id}")
            ends.append((eid, port))
        (a_eid, a), (b_eid, b) = ends
        if a_eid == b_eid:
            raise ValueError("A connection joins two different equipment")
        if a["direction"] != "out" or b["direction"] != "in":
            raise ValueError(f"Connect an outlet to an inlet ({a['label']} → {b['label']})")
        if CONNECTION_MEDIA[a["medium"]] != CONNECTION_MEDIA[b["medium"]]:
            raise ValueError(
                f"Medium mismatch: {a['label']} carries {a['medium']}, "
                f"{b['label']} carries {b['medium']}"
            )
        medium = conn.get("medium", a["medium"])
        if medium not in (a["medium"], b["medium"]):
            raise ValueError("Connection medium must match its ports")
        key = (a_eid, a["id"], b_eid, b["id"])
        if key in seen:
            raise ValueError("Duplicate connection")
        seen.add(key)
        cleaned.append(
            {
                "from": {"equipment": a_eid, "port": a["id"]},
                "to": {"equipment": b_eid, "port": b["id"]},
                "medium": medium,
                "confirmed": True,
            }
        )
    return {"id": sid, "name": name, "members": list(members), "connections": cleaned}


def composition(system, items, catalog):
    """What the dashboard will contain, for the administrator to review before creating it."""
    out = []
    for eid in system["members"]:
        record = items[eid]
        template = template_by_id(catalog, record["template_id"])
        out.append(
            {
                "id": eid,
                "name": record["name"],
                "template": template["name"],
                "ports": ports(template),
                "mapped": sum(
                    1
                    for p in template["points"]
                    if record["bindings"].get(p["tag"], {}).get("entity_id")
                ),
                "points": len(template["points"]),
            }
        )
    return out
