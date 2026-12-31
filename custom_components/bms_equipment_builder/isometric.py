"""Isometric drawing of a machine, offered next to its P&ID on generated pages.

The drawing is a card shipped with the integration (``frontend/pid-cards.js``). This module only
says which mapped entity goes where. It follows the rules of the P&ID: nothing is guessed from
entity names for the process points, an unmapped point is not drawn, and a mapped point that has
no place on the drawing is listed under it.
"""

from __future__ import annotations

import re

from . import overrides

SWITCH = "custom:bms-pid-switch-card"
AHU = "custom:bms-ahu-isometric-card"
VIEWS = ("both", "pid", "isometric")

# Template point -> place on the drawing.
AHU_POINTS = {
    "OAT": "outdoor",
    "PREHEAT_TEMP": "post",
    "MAT": "mixed",
    "RAT": "ret",
    "SAT": "supply",
    "SAT_SP": "sp",
    "OA_DAMPER": "oa",
    "RA_DAMPER": "ra",
    "HTG_VALVE_CMD": "heat",
    "CLG_VALVE_CMD": "cool",
    "FILTER_DP": "filter",
    "DUCT_STATIC": "static",
    "DUCT_STATIC_SP": "staticSp",
    "SF_PROOF": "proof",
    "SF_CMD": "command",
    "VFD_SPEED": "speed",
}
# Outputs whose Auto/Manual state is shown: place on the drawing -> points that show the output.
AHU_OUTPUTS = {
    "oa": ("OA_DAMPER",),
    "ra": ("RA_DAMPER",),
    "heat": ("HTG_VALVE_CMD",),
    "cool": ("CLG_VALVE_CMD",),
    "fan": ("SF_CMD", "SF_PROOF"),
}
SAFETIES = {"FREEZE_TRIP": "Freeze trip", "STATIC_LIMIT": "High static trip"}
OFFLINE = re.compile(r"\boffline\b|\bcomm(s|unications?)?\b", re.I)


def _curated(sections):
    """(entity, label) of the machine's curated read-only entities."""
    sections = sections or {}
    return [
        item for key in ("status", "process", "diagnostics") for item in sections.get(key) or []
    ]


def _one(items):
    """The entity when exactly one matches; several candidates are never chosen from."""
    found = {eid for eid, _label in items}
    return found.pop() if len(found) == 1 else None


def _flag(items, pattern):
    """The one binary sensor whose label matches."""
    rx = re.compile(pattern, re.I)
    return _one(i for i in items if i[0].startswith("binary_sensor.") and rx.search(i[1]))


def ahu_card(record, template, bindings, model, sections, info, sensors):
    """Configuration of the isometric card for one air handling unit."""
    tags = {p["tag"] for p in template["points"]}
    entities = {key: bindings[tag] for tag, key in AHU_POINTS.items() if bindings.get(tag)}
    used = set(entities.values())

    curated = _curated(sections)
    named = {
        "status": model.get("status"),
        "economizer": _flag(curated, r"economi[sz]er.*\bactive"),
        "override": _flag(curated, r"override.*\bactive"),
        # The only motor current of a machine whose only mapped fan is the supply fan.
        "amps": None
        if bindings.get("RF_PROOF") or bindings.get("RF_CMD")
        else _one(i for i in curated if (info.get(i[0]) or {}).get("unit") == "A"),
    }
    alarms = model.get("alarms") or []
    named["offline"] = next((e for e, label in alarms if OFFLINE.search(label)), None)
    entities.update({k: v for k, v in named.items() if v})

    trips = [(bindings[t], label) for t, label in SAFETIES.items() if bindings.get(t)]
    listed = {e for e, _label in trips}
    trips += [(e, label) for e, label in alarms if e not in listed and e != named["offline"]]

    modes = {}
    for link in overrides.links(record, sensors or {}, set(bindings.values())):
        for key, points in AHU_OUTPUTS.items():
            if key not in modes and any(bindings.get(t) in link["entities"] for t in points):
                modes[key] = link["mode_entity"]
                break

    extra = [
        {"entity": bindings[p["tag"]], "label": p["label"]}
        for p in template["points"]
        if bindings.get(p["tag"]) and p["tag"] not in AHU_POINTS and p["tag"] not in SAFETIES
    ]
    return {
        "type": AHU,
        "title": record["name"],
        # Before the mixing box only when a temperature after the preheat coil is mapped.
        "heating": None
        if "HTG_VALVE_CMD" not in tags
        else "preheat"
        if bindings.get("PREHEAT_TEMP")
        else "main",
        "cooling": "CLG_VALVE_CMD" in tags,
        "entities": entities,
        "modes": modes,
        "alarms": [{"entity": e, "label": label} for e, label in trips],
        "extra": [e for e in extra if e["entity"] not in used],
    }


# Families that have an isometric drawing; every other machine keeps its P&ID alone.
FAMILIES = {"air_handling_unit": ahu_card}


def card(record, template, bindings, model, sections, info, sensors):
    """The isometric card of a machine, or None: no drawing for the family, or nothing mapped."""
    build = FAMILIES.get(template["family"])
    if not build or not bindings:
        return None
    return build(record, template, bindings, model, sections, info or {}, sensors)


def with_isometric(drawing_card, iso, record, choice="both"):
    """The drawing of a page: the P&ID, the isometric, or both behind a selector."""
    if iso is None or choice == "pid":
        return drawing_card
    if choice == "isometric":
        return iso
    return {
        "type": SWITCH,
        "machine": record["id"],
        "keys": ["pid", "isometric"],
        "labels": ["P&ID", "Isometric"],
        "default": "pid",
        "cards": [drawing_card, iso],
    }
