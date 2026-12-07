"""Sort an equipment's curated monitor entities into dashboard sections.

Records carry ``monitor_entities`` ({entity_id, label, category}) curated by an engineer, with
categories ``point``, ``status``, ``setting`` and ``alarm``. Categories are a hint: an entity
is placed by what it is (domain, device class) first, then by its name. Nothing here reads or
writes Home Assistant; ``info`` holds the unit, device class and name of each entity as Home
Assistant reports them when the dashboard is generated.

Safety: settings whose name says limit, trip, alarm, interlock, safety, freeze or auto reset
are *protected*. Dashboards show them read only, also when the Settings tab is operable.
"""

from __future__ import annotations

import re

CONTROL_DOMAINS = (
    "number.",
    "input_number.",
    "switch.",
    "input_boolean.",
    "select.",
    "input_select.",
)
ACTION_DOMAINS = ("button.", "input_button.")
PROTECTED = re.compile(r"trip|interlock|safety|(?<!rate )limit|alarm|freeze|auto[ _]?reset", re.I)
ALARM_NAME = re.compile(r"alarm|fault|fail|offline|trip|\bhigh\b|\blow\b|lockout", re.I)
DIAGNOSTIC = re.compile(
    r"volt|\binput\b|status code|watchdog|written|reverse|signal|rssi|uptime", re.I
)
RUN_NAME = re.compile(r"running|\bcommand\b|\bproof\b|\brun\b", re.I)
ALARM_CLASSES = ("problem", "safety", "smoke", "gas", "heat", "cold", "moisture", "tamper")

# Engineering setting groups, first match wins (entity_id and label are searched).
SETTING_GROUPS = (
    (
        "Setpoints & reset",
        re.compile(r"setpoint|\bsp\b|_sp\b|reset (low|high)|oat reset|deadband", re.I),
    ),
    ("Valve & PID", re.compile(r"valve|\bkp\b|\bki\b|\bkd\b|\bpid\b|integral|rate", re.I)),
    (
        "Pumps & rotation",
        re.compile(r"pump|\blead\b|\blag\b|alternat|rotation|postrun|proof", re.I),
    ),
    ("Fans & dampers", re.compile(r"\bfan\b|damper|vfd|speed|economi", re.I)),
    ("Enable & schedules", re.compile(r"enable|disable|schedule|occup|\bmode\b", re.I)),
    ("Limits & alarms", PROTECTED),
    (
        "Sensors & transducers",
        re.compile(r"\bct\b|span|volt|transducer|sensor|offset|calib|pressure", re.I),
    ),
)


def short_name(label, equipment_name):
    """'HX-504 Steam Valve Kp' -> 'Steam Valve Kp' (the equipment name prefix is dropped)."""
    label = (label or "").strip()
    for prefix in {
        equipment_name,
        equipment_name.replace("-", ""),
        equipment_name.replace("-", " "),
    }:
        if prefix and label.lower().startswith(prefix.lower() + " "):
            return label[len(prefix) + 1 :].strip() or label
        # controller tag first: 'T3BB HX302 Kp' / 'DA HX-404 Supply Temp' -> 'Kp' / 'Supply Temp'
        i = f" {label.lower()} ".find(f" {prefix.lower()} ") if prefix else -1
        if 0 < i and len(label[:i].split()) <= 2:
            rest = label[i + len(prefix) :].strip()
            if rest:
                return rest
    return label


def is_operator(eid, text):
    """Day-to-day operator controls: on/off and mode switches and selects, plus manual values
    and lead selection. Tuning numbers (gains, delays, spans) stay engineering settings."""
    if eid.startswith(("switch.", "input_boolean.", "select.", "input_select.")):
        return True
    return bool(re.search(r"\bmanual\b|\blead\b", text, re.I))


def setting_group(text):
    return next((name for name, rx in SETTING_GROUPS if rx.search(text)), "Other settings")


def classify(record, bound, info):
    """Sections for one equipment.

    bound: entity IDs already shown as template points. info: {entity_id: {unit, device_class,
    name}} for entities that exist. Returns lists of (entity_id, short label) per section, and
    engineering settings grouped (in SETTING_GROUPS order).
    """
    out = {
        "controls": [],
        "settings": {},
        "protected": [],
        "alarms": [],
        "status": [],
        "process": [],
        "diagnostics": [],
        "actions": [],
    }
    seen = set()
    for item in record.get("monitor_entities") or []:
        eid = item.get("entity_id") or ""
        if not eid or eid in seen or eid not in info:
            continue
        seen.add(eid)
        meta = info[eid]
        label = short_name(item.get("label") or meta.get("name") or eid, record["name"])
        text = f"{eid.split('.', 1)[1].replace('_', ' ')} {label}"
        category = item.get("category") or "point"
        if eid.startswith(ACTION_DOMAINS):
            out["actions"].append((eid, label))
        elif eid.startswith(CONTROL_DOMAINS) and eid in bound:
            continue  # already shown as a template setpoint or command
        elif eid.startswith(CONTROL_DOMAINS):
            if PROTECTED.search(text):
                out["protected"].append((eid, label))
            elif is_operator(eid, text):
                out["controls"].append((eid, label))
            else:
                out["settings"].setdefault(setting_group(text), []).append((eid, label))
        elif eid.startswith("binary_sensor.") and (
            category == "alarm"
            or meta.get("device_class") in ALARM_CLASSES
            or ALARM_NAME.search(text)
        ):
            out["alarms"].append((eid, label))
        elif eid in bound:
            continue
        elif category == "status" or eid.startswith("binary_sensor.") or RUN_NAME.search(text):
            out["status"].append((eid, label))
        elif DIAGNOSTIC.search(text):
            out["diagnostics"].append((eid, label))
        else:
            out["process"].append((eid, label))
    out["settings"] = {
        name: out["settings"][name]
        for name in [g for g, _rx in SETTING_GROUPS] + ["Other settings"]
        if name in out["settings"]
    }
    return out


def trend_groups(entities, info, bound_units=None):
    """Numeric entities grouped by unit for trend graphs: [(title, [entity_id, ...])]."""
    titles = {
        "°F": "Temperatures",
        "°C": "Temperatures",
        "%": "Valves, dampers & outputs",
        "A": "Motor currents",
        "psi": "Pressures",
        "inH₂O": "Air pressures",
        "Hz": "Speeds",
    }
    groups = {}
    for eid in entities:
        meta = info.get(eid) or {}
        unit = meta.get("unit")
        if not unit or not eid.startswith(("sensor.", "number.", "input_number.")):
            continue
        groups.setdefault(titles.get(unit, f"Values in {unit}"), [])
        if eid not in groups[titles.get(unit, f"Values in {unit}")]:
            groups[titles.get(unit, f"Values in {unit}")].append(eid)
    return [(title, ents[:6]) for title, ents in groups.items() if ents]


def entity_prefix(entity_ids, share=0.6):
    """Object-id prefix most of an equipment's entities share ('hx_504_'), or None.

    Used only to find the equipment's own action buttons (alarm reset) that the curated list
    may not hold; a prefix must cover ``share`` of the entities and be at least 4 characters.
    """
    objects = [e.split(".", 1)[1] for e in entity_ids if "." in e]
    if len(objects) < 3:
        return None
    best = None
    for n in (1, 2, 3):
        counts = {}
        for o in objects:
            parts = o.split("_")
            if len(parts) > n:
                key = "_".join(parts[:n]) + "_"
                counts[key] = counts.get(key, 0) + 1
        if not counts:
            break
        key, hits = max(counts.items(), key=lambda kv: kv[1])
        if hits >= share * len(objects) and len(key) >= 4:
            best = key
    return best
