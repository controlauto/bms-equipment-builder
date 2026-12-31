"""One machine page in the operator layout: navigation, status banner, drawing, operator
controls, process & pumps, 24-hour trends, engineering adjustments, alarms and configuration.

``page_model`` decides *what* goes where from the template points and the curated monitor
entities; two renderers decide *how* it looks:

* ``native``: core Home Assistant cards only (tile, entities, history-graph, logbook,
  markdown, heading, grid). Works on every installation.
* ``enhanced``: the same page drawn with the community cards ``custom:button-card`` and
  ``card-mod`` (pill navigation, status banner with mode chips and KPI tiles, +/- boxes,
  accent-coloured engineering groups, outdoor reset curve). Used only where both cards are
  installed.

Safety: protected settings (limits, trips, alarm thresholds, interlocks, safeties) are always
read only; nothing is operable unless the page is ``writable`` (option on, machine not locked).
Editable fields carry their group's accent colour; monitored values stay neutral.
"""

from __future__ import annotations

import json
import re

from .extras import PROTECTED

CONTROL_DOMAINS = (
    "number.",
    "input_number.",
    "switch.",
    "input_boolean.",
    "select.",
    "input_select.",
)
NUMBER_DOMAINS = ("number.", "input_number.")
TOGGLE_DOMAINS = ("switch.", "input_boolean.")
SELECT_DOMAINS = ("select.", "input_select.")
PROTECTED_ROLES = ("safety_feedback", "safety", "interlock")

# Palette of the enhanced style (dark control-room look).
BG, CARD, INNER, BORDER, INNER_BORDER = "#0a1017", "#101922", "#0c141c", "#1d2a37", "#1a2531"
TEXT, MUTED = "#e8eef4", "#8494a5"
OK, WARN, BAD = "#34d399", "#fbbf24", "#f87171"

# Engineering groups: key, accent colour, native tile colour, matcher. First match wins, so
# the specific ones (transducers, limits) come before the broad ones (setpoints, valves).
ACCENT = {
    "setpoint": ("#a78bfa", "purple"),
    "valve": ("#f59e0b", "amber"),
    "pump": ("#38bdf8", "light-blue"),
    "fan": ("#22d3ee", "cyan"),
    "limits": ("#f87171", "red"),
    "transducer": ("#64748b", "blue-grey"),
    "diagnostics": ("#64748b", "blue-grey"),
    "other": ("#94a3b8", "grey"),
}
MATCH = (
    (
        "transducer",
        re.compile(r"\bct\b|span|transducer|pressure|\bdp\b|offset|calib|reverse", re.I),
    ),
    (
        "limits",
        re.compile(
            r"trip|auto[ _]?reset|(?<!rate )limit|freeze|safety|interlock|"
            r"heating (enable|disable)|outdoor heating",
            re.I,
        ),
    ),
    (
        "setpoint",
        re.compile(
            r"setpoint|\bsp\b|_sp\b|reset (oat |outdoor )?(low|high)|oat reset|outdoor reset|deadband",
            re.I,
        ),
    ),
    ("valve", re.compile(r"valve|\bkp\b|\bki\b|\bkd\b|\bpid\b|integral", re.I)),
    ("pump", re.compile(r"pump|\blead\b|\blag\b|alternat|rotation|postrun", re.I)),
    ("fan", re.compile(r"\bfan\b|damper|vfd|speed|economi", re.I)),
    ("limits", re.compile(r"enable|disable|schedule|occup|\bmode\b", re.I)),
)
GROUP_ORDER = ("setpoint", "valve", "pump", "fan", "limits", "diagnostics", "transducer", "other")

PUMP_TEXT = re.compile(r"pump|\blead\b|\blag\b|alternat|\brunning\b|proof", re.I)
LINK_TEXT = re.compile(
    r"(?<![a-z])oat(?![a-z])|outdoor|watchdog|written|heat (allow|request)|offline|modbus|comm|"
    r"\benable\b",
    re.I,
)
OAT = r"(?<![a-z])oat(?![a-z])|outdoor"
RESET_OAT = r"reset ((oat?|outdoor( air)?( temp(erature)?)?) )?%s\b"
RESET_SP = r"%s supply|reset (supply )?(sp|setpoint) %s\b"
SENSOR_FAULT = re.compile(r"sensor|offline|modbus|comm", re.I)
TEMP_UNITS = ("°F", "°C")
PRESSURE_UNITS = ("psi", "inH₂O", "inH2O", "kPa", "Pa", "bar")


def group_of(text):
    return next((key for key, rx in MATCH if rx.search(text)), "other")


def _text(eid, label):
    return f"{eid.split('.', 1)[1].replace('_', ' ')} {label}"


def _unit(info, eid):
    return (info.get(eid) or {}).get("unit")


def _group_title(key, items):
    labels = " ".join(label for _e, label in items).lower()
    if key == "setpoint":
        return "Supply setpoint" if "supply" in labels else "Setpoints & reset"
    if key == "valve":
        return "Steam valve control" if "steam" in labels else "Valve control"
    if key == "pump":
        return "Pump rotation"
    if key == "fan":
        return "Fans & dampers"
    if key == "limits":
        return "Heating enable and limits" if "heat" in labels else "Enable and limits"
    if key == "transducer":
        return "Transducers & CTs" if re.search(r"\bct\b", labels) else "Transducers"
    if key == "diagnostics":
        return "Sensor diagnostics"
    return "Other settings"


def _system_enable(label):
    return re.fullmatch(r"(system |unit )?enable[d]?", label.strip(), re.I) is not None


def page_model(record, template, drawing, sections, info, writable, bindings):
    """Everything the page shows, grouped; no card syntax here."""
    sections = sections or {}
    info = info or {}
    curated = {m.get("entity_id"): m.get("label") for m in record.get("monitor_entities") or []}
    names = {}
    for eid, label in (
        sections.get("controls", [])
        + sections.get("protected", [])
        + [i for items in (sections.get("settings") or {}).values() for i in items]
        + sections.get("status", [])
        + sections.get("process", [])
        + sections.get("diagnostics", [])
        + sections.get("alarms", [])
        + sections.get("actions", [])
    ):
        names[eid] = label
    points = {p["tag"]: p for p in template["points"]}
    bound = []  # (tag, entity, label) in template order
    for p in template["points"]:
        eid = bindings.get(p["tag"])
        if not eid:
            continue
        anchor = (drawing.get("anchors") or {}).get(p["tag"], {})
        label = names.get(eid) or (
            _short(curated.get(eid), record["name"]) if curated.get(eid) else None
        )
        if label and "_" in label:  # an identifier, not a name
            label = None
        bound.append((p["tag"], eid, label or p["label"] or anchor.get("label")))
    for _tag, eid, label in bound:
        if "_" in names.get(eid, "_"):
            names[eid] = label
    order = {eid: i for i, eid in enumerate(curated)}

    # Operator controls: writable template setpoints/commands, then the curated operator ones.
    controls = []
    for tag, eid, label in bound:
        p = points[tag]
        if eid.startswith(CONTROL_DOMAINS) and p["role"] in ("setpoint", "command", "status"):
            if p["role"] not in PROTECTED_ROLES and not PROTECTED.search(_text(eid, label)):
                controls.append((eid, label))
    controls += [c for c in sections.get("controls", []) if c[0] not in {e for e, _ in controls}]
    rank = {"setpoint": 1, "pump": 2, "limits": 3, "valve": 4, "fan": 5}
    controls.sort(
        key=lambda c: (
            0 if _system_enable(c[1]) else rank.get(group_of(_text(*c)), 6),
            order.get(c[0], -1),
        )
    )
    controls = [
        {
            "entity": e,
            "label": "System enable" if _system_enable(label) else label,
            "group": group_of(_text(e, label)),
        }
        for e, label in controls
    ]

    # Engineering: every adjustable entity in its group; protected ones read only.
    engineering = {}
    protected = {e for e, _ in sections.get("protected", [])}
    adjustable = [(c["entity"], names.get(c["entity"], c["label"])) for c in controls]
    adjustable += [i for items in (sections.get("settings") or {}).values() for i in items]
    adjustable += sections.get("protected", [])
    seen = set()
    for eid, label in sorted(adjustable, key=lambda i: order.get(i[0], -1)):
        if eid in seen or _system_enable(label):
            continue
        seen.add(eid)
        key = group_of(_text(eid, label))
        engineering.setdefault(key, []).append(
            {"entity": eid, "label": label, "protected": eid in protected}
        )
    for tag, eid, label in bound:  # computed setpoints beside the values that make them
        if points[tag]["role"] == "setpoint" and not eid.startswith(CONTROL_DOMAINS):
            engineering.setdefault("setpoint", []).append(
                {"entity": eid, "label": label, "protected": True}
            )
    diag = []
    for eid, label in sections.get("diagnostics", []):
        if group_of(_text(eid, label)) == "transducer" and not re.search(
            r"volt|input", _text(eid, label), re.I
        ):
            engineering.setdefault("transducer", []).append(
                {"entity": eid, "label": label, "protected": True}
            )
        elif LINK_TEXT.search(_text(eid, label)) and not re.search(r"volt|input|code", label, re.I):
            continue  # shown with the outdoor air / communication values
        else:
            diag.append((eid, label))
    diag = [
        (e, label) for e, label in sections.get("alarms", []) if SENSOR_FAULT.search(label)
    ] + diag
    diag += [(e, label) for e, label in sections.get("status", []) if "code" in label.lower()]
    if diag:
        engineering["diagnostics"] = [
            {"entity": e, "label": label, "protected": True} for e, label in diag
        ]
    groups = []
    for key in GROUP_ORDER:
        items = engineering.get(key)
        if items:
            title = _group_title(key, [(i["entity"], i["label"]) for i in items])
            groups.append({"key": key, "title": title, "items": items})

    # Process & pumps: read-only values in three lists.
    alarms = list(sections.get("alarms", []))
    alarm_ids = {e for e, _ in alarms}
    diag_ids = {e for e, _ in diag}
    reads = [(e, label) for tag, e, label in bound if not e.startswith(CONTROL_DOMAINS)]
    reads += [
        i
        for i in sections.get("status", [])
        + sections.get("process", [])
        + sections.get("diagnostics", [])
        if i[0] not in {e for e, _ in reads}
    ]
    writable_words = [_words(c) for c in adjustable_labels(controls, sections)]
    in_groups = {i["entity"] for g in groups for i in g["items"] if g["key"] == "transducer"}
    reads = [r for r in reads if not _readback(r[1], writable_words) and r[0] not in in_groups]
    reads = [
        r
        for r in sorted(reads, key=lambda r: (0 if "status" in r[1].lower() else 1,))
        if r[0] not in alarm_ids and r[0] not in diag_ids
    ]
    process, pumps, link = [], [], []
    for eid, label in reads:
        text = _text(eid, label)
        if PUMP_TEXT.search(text):
            pumps.append((eid, label))
        elif LINK_TEXT.search(text):
            link.append((eid, label))
        else:
            process.append((eid, label))
    link += [(e, label) for e, label in alarms if re.search(r"offline|comm", label, re.I)]
    oat = any(re.search(OAT, label, re.I) for _e, label in link)
    lists = [
        ("Process", process),
        ("Pumps" if any("pump" in label.lower() for _e, label in pumps) else "Run & lead", pumps),
        ("Outdoor reset / OAT link" if oat else "Status & communication", link),
    ]

    # 24-hour trends, the way operators compare values.
    def units(eid):
        return _unit(info, eid)

    numeric = [(e, label) for e, label in reads if e.startswith("sensor.")]
    temps = [
        (e, label)
        for e, label in numeric
        if units(e) in TEMP_UNITS
        and not re.search(r"delta|written|reset|\bmin\b|\bmax\b", label, re.I)
    ]
    temps.sort(
        key=lambda r: (
            (1 if re.search(OAT, r[1], re.I) else 0)
            + (2 if re.search(r"\bsp\b|setpoint", r[1], re.I) else 0)
        )
    )
    pct = [
        (e, label)
        for e, label in numeric
        if units(e) == "%" and not re.search(r"integral", label, re.I)
    ]
    pct += [
        (c["entity"], c["label"])
        for c in controls
        if c["entity"].startswith(NUMBER_DOMAINS) and units(c["entity"]) == "%"
    ]
    runs = [
        (e, label)
        for tag, e, label in bound
        if e.startswith("binary_sensor.") and points[tag]["role"] == "feedback"
    ]
    runs += [
        (e, label)
        for e, label in sections.get("status", [])
        if e.startswith("binary_sensor.") and re.search(r"running|proof|\brun\b", label, re.I)
    ]
    press = [(e, label) for e, label in numeric if units(e) in PRESSURE_UNITS]
    valve_word = "Steam valve" if any("steam" in label.lower() for _e, label in pct) else "Valve"
    all_valves = all("valve" in label.lower() for _e, label in pct)
    trends = [
        ("Temperature", temps[:4]),
        (f"{valve_word} demand" if all_valves else "Outputs", _dedupe(pct)[:4]),
        (
            "Pumps" if any("pump" in label.lower() for _e, label in runs) else "Run states",
            _dedupe(runs)[:4],
        ),
        ("Pressure", press[:4]),
    ]
    if not runs:
        amps = [(e, label) for e, label in numeric if units(e) == "A"]
        trends.append(("Motor current", amps[:4]))

    # Banner: status line, alarm pill, mode chips and key values.
    status = next(
        (
            e
            for e, label in sorted(sections.get("status", []), key=lambda r: len(r[1]))
            if e.startswith("sensor.") and label.lower().endswith("status")
        ),
        None,
    )
    offline = next((e for e, label in alarms if re.search(r"offline|comm", label, re.I)), None)
    general = [e for e, label in alarms if re.search(r"general|common", label, re.I)]
    specific = [e for e, _ in alarms if e != offline and e not in general]
    manual = next(
        (
            c["entity"]
            for c in controls
            if c["entity"].startswith(TOGGLE_DOMAINS) and "manual" in c["label"].lower()
        ),
        None,
    )
    chips = []
    for c in controls:
        e, label = c["entity"], c["label"]
        if e.startswith(TOGGLE_DOMAINS):
            low = label.lower()
            if _system_enable(label) or low == "system enable":
                chips.append(("System", e, "Enabled", "Disabled", "on"))
            elif re.search(r"\b(outdoor|oat?) reset\b", low):
                chips.append(("Setpoint", e, "Outdoor reset", "Manual", "on"))
            elif "manual" in low:
                chips.append(
                    (re.sub(r"(?i)\s*manual mode", "", label) or "Mode", e, "Manual", "Auto", "off")
                )
            elif "enable" in low:
                chips.append((re.sub(r"(?i)^outdoor\s+", "", label), e, "On", "Off", "on"))
        elif e.startswith(NUMBER_DOMAINS) and re.search(r"\blead\b", label, re.I):
            chips.append((label, e, None, None, None))
    running = next(
        (
            e
            for e, label in sections.get("status", [])
            if e.startswith("binary_sensor.") and label.lower() == "running"
        ),
        None,
    )
    if running:
        chips.append(("Running", running, "Yes", "No", "on"))
    rank_chip = {"System": 0, "Running": 1, "Setpoint": 3}
    chips.sort(
        key=lambda c: rank_chip.get(c[0], 5 if c[2] is None else (4 if c[2] == "Manual" else 2))
    )
    kpis = []
    cands = [(e, label) for e, label in reads if e.startswith("sensor.")]

    def pick(pred, color, limit=1):
        found = [r for r in cands if pred(r) and r[0] not in {k["entity"] for k in kpis}][:limit]
        for e, label in found:
            kpis.append({"entity": e, "label": label, "unit": units(e) or "", "color": color})

    is_sp = lambda r: re.search(r"\bsp\b|setpoint", r[1], re.I)  # noqa: E731
    is_oat = lambda r: re.search(OAT, r[1], re.I)  # noqa: E731
    pick(
        lambda r: (
            units(r[0]) in TEMP_UNITS
            and not is_sp(r)
            and not is_oat(r)
            and not re.search(r"delta|written|reset|\bmin\b|\bmax\b", r[1], re.I)
        ),
        "heat",
        2,
    )
    pick(lambda r: units(r[0]) in TEMP_UNITS and is_oat(r) and "written" not in r[1].lower(), "air")
    pick(lambda r: re.search(r"delta", r[1], re.I), TEXT)
    pick(
        lambda r: (
            units(r[0]) in TEMP_UNITS
            and is_sp(r)
            and not re.search(r"\bmin\b|\bmax\b|reset", r[1], re.I)
        ),
        "#a78bfa",
    )
    pick(lambda r: units(r[0]) == "%" and "integral" not in r[1].lower(), "#f59e0b")
    pick(lambda r: re.search(r"active pump|lead pump", r[1], re.I), "#38bdf8")
    pick(lambda r: units(r[0]) in PRESSURE_UNITS, TEXT)
    kpis = kpis[:7]

    curve = None
    setp = {
        i["entity"]: i["label"].lower()
        for g in groups
        for i in g["items"]
        if i["entity"].startswith(NUMBER_DOMAINS)
    }

    def find(rx):
        return next((e for e, label in setp.items() if re.search(rx, label)), None)

    oat_point = next((e for tag, e, _l in bound if tag == "OAT"), None)
    sp_point = next(
        (
            e
            for tag, e, _l in bound
            if points[tag]["role"] == "setpoint" and e.startswith(("sensor.",) + NUMBER_DOMAINS)
        ),
        None,
    )
    parts = {
        # Both word orders: "OAT Reset Low" and "Reset OAT Low"; "Maximum Supply Setpoint"
        # and "Reset SP Max".
        "oc": find(RESET_OAT % "lo(w)?"),
        "ow": find(RESET_OAT % "hi(gh)?"),
        "sc": find(RESET_SP % ("max(imum)?", "max(imum)?")),
        "sw": find(RESET_SP % ("min(imum)?", "min(imum)?")),
    }
    if all(parts.values()) and oat_point and sp_point:
        curve = {
            **parts,
            "on": find(r"heating enable|\boat on\b"),
            "off": find(r"heating disable|\boat off\b"),
            "oat": oat_point,
            "sp": sp_point,
            "autoE": next((c[1] for c in chips if c[0] == "Setpoint"), None),
            "autoOn": "on",
            "flat": False,
        }

    return {
        "title": record["name"],
        "subtitle": " · ".join(x for x in (template["name"], record.get("location")) if x),
        "status": status,
        "offline": offline,
        "general": general,
        "specific": specific,
        "manual": manual,
        "chips": chips[:6],
        "kpis": kpis,
        "controls": controls,
        "lists": [(t, _dedupe(items)) for t, items in lists if items],
        "trends": [(t, items) for t, items in trends if items],
        "groups": groups,
        "alarms": alarms,
        "logbook": [e for e, _ in alarms]
        + [e for e, label in sections.get("status", []) if "status" in label.lower()],
        "actions": list(sections.get("actions", [])),
        "curve": curve,
        "writable": writable,
    }


def _dedupe(items):
    out, seen = [], set()
    for e, label in items:
        if e not in seen:
            seen.add(e)
            out.append((e, label))
    return out


def _short(label, name):
    from .extras import short_name

    return short_name(label, name)


# --------------------------------------------------------------------------- native renderer


def _native_tile(eid, label, group, writable, inline=False):
    tile = {"type": "tile", "entity": eid, "name": label, "state_content": "state"}
    feature = None
    if writable:
        if eid.startswith(NUMBER_DOMAINS):
            feature = {"type": "numeric-input", "style": "buttons"}
        elif eid.startswith(TOGGLE_DOMAINS):
            feature = {"type": "toggle"}
        elif eid.startswith(SELECT_DOMAINS):
            feature = {"type": "select-options"}
    if feature:
        tile.update(
            {
                "color": ACCENT[group][1],
                "features": [feature],
                "features_position": "inline" if inline else "bottom",
                "tap_action": {"action": "more-info"},
                "icon_tap_action": {"action": "none"},
            }
        )
    else:
        tile.update(
            {
                "color": "disabled",
                "tap_action": {"action": "more-info"},
                "icon_tap_action": {"action": "none"},
                "hold_action": {"action": "none"},
                "double_tap_action": {"action": "none"},
            }
        )
    return tile


def _rows(items):
    return [{"entity": e, "name": label} for e, label in items]


def native_cards(model, drawing_card, extra, filled, responsive):
    """Core cards only. ``filled``/``responsive`` are the no-gap grid helpers of views."""
    m = model
    alarm_ids = m["specific"] + m["general"] + ([m["offline"]] if m["offline"] else [])
    pill = (
        "{% set n = ["
        + ", ".join(f"'{e}'" for e in m["specific"])
        + "] | select('is_state', 'on') | list | count %}"
        + (
            "{% if not is_state('" + m["offline"] + "', 'off') %}🔴 **Controller offline**"
            if m["offline"]
            else "{% if false %}"
        )
        + "{% elif n %}🔴 **{{ n }} active alarm{{ 's' if n > 1 else '' }}**"
        + (
            "{% elif "
            + " or ".join(f"is_state('{e}', 'on')" for e in m["general"])
            + " %}🔴 **General alarm**"
            if m["general"]
            else ""
        )
        + (
            "{% elif is_state('" + m["manual"] + "', 'on') %}🟠 **Manual mode**"
            if m["manual"]
            else ""
        )
        + "{% else %}🟢 **All normal**{% endif %}"
    )
    chips = []
    for label, eid, on, off, _good in m["chips"]:
        if on is None:
            chips.append(f"{label} **{{{{ states('{eid}') | int(0) }}}}**")
        else:
            chips.append(f"{label} **{{{{ '{on}' if is_state('{eid}', 'on') else '{off}' }}}}**")
    status = f" · {{{{ states('{m['status']}') }}}}" if m["status"] else ""
    head = [f"## {m['title']}", f"{m['subtitle']}{status} — {pill}"]
    if chips:
        head.append(" · ".join(chips))
    head += extra
    cards = [{"type": "markdown", "content": "\n\n".join(head)}]
    if m["kpis"]:
        kpis = [
            {
                "type": "tile",
                "entity": k["entity"],
                "name": k["label"],
                "state_content": "state",
                "color": "disabled",
                "vertical": True,
                "tap_action": {"action": "more-info"},
                "icon_tap_action": {"action": "none"},
            }
            for k in m["kpis"]
        ]
        cards += responsive(kpis, (min(7, len(kpis)), 4, 2))
    cards.append(drawing_card)
    if alarm_ids:
        cards.append(
            {
                "type": "entity-filter",
                "entities": [{"entity": e, "name": label} for e, label in m["alarms"]],
                "conditions": [{"condition": "state", "state": "on"}],
                "card": {"type": "entities", "title": "Active alarms", "state_color": True},
                "show_empty": False,
            }
        )
    if m["controls"]:
        cards.append(_heading("Operator controls", "mdi:tune-vertical"))
        tiles = [
            _native_tile(c["entity"], c["label"], c["group"], m["writable"]) for c in m["controls"]
        ]
        cards += responsive(tiles, (4, 2, 1))
    if m["lists"]:
        cards.append(_heading("Process & pumps", "mdi:gauge"))
        lists = [
            {"type": "entities", "title": t, "state_color": True, "entities": _rows(items)}
            for t, items in m["lists"]
        ]
        cards += responsive(lists, (len(lists), 1, 1))
    if m["trends"]:
        cards.append(_heading("24-hour trends", "mdi:chart-line"))
        graphs = [
            {"type": "history-graph", "title": t, "hours_to_show": 24, "entities": _rows(items)}
            for t, items in m["trends"]
        ]
        cards += responsive(graphs, (2, 2, 1))
    if m["groups"]:
        cards.append(_heading("Engineering adjustments", "mdi:cog-outline"))
        group_cards = [
            {
                "type": "vertical-stack",
                "title": g["title"],
                "cards": [
                    _native_tile(
                        i["entity"],
                        i["label"]
                        + (
                            " 🔒"
                            if i["protected"] and i["entity"].startswith(CONTROL_DOMAINS)
                            else ""
                        ),
                        g["key"],
                        m["writable"] and not i["protected"],
                        inline=True,
                    )
                    for i in g["items"]
                ],
            }
            for g in m["groups"]
        ]
        cards += responsive(group_cards, (3, 2, 1))
    if m["alarms"] or m["actions"]:
        cards.append(_heading("Alarms", "mdi:alarm-light"))
        pair = []
        if m["alarms"]:
            pair.append(
                {
                    "type": "entities",
                    "title": "Active conditions",
                    "state_color": True,
                    "entities": _rows(m["alarms"]),
                }
            )
        if m["logbook"]:
            pair.append(
                {
                    "type": "logbook",
                    "title": "Alarm and event history",
                    "hours_to_show": 72,
                    "target": {"entity_id": m["logbook"]},
                }
            )
        cards += responsive(pair, (len(pair), len(pair), 1)) if pair else []
        if m["writable"]:
            for eid, label in m["actions"]:
                cards.append(
                    {
                        "type": "tile",
                        "entity": eid,
                        "name": label,
                        "color": "red",
                        "tap_action": {
                            "action": "perform-action",
                            "perform_action": "button.press",
                            "target": {"entity_id": eid},
                            "confirmation": {"text": f"{label}: press now?"},
                        },
                        "icon_tap_action": {"action": "none"},
                    }
                )
    return cards


def _heading(text, icon):
    return {"type": "heading", "heading": text, "heading_style": "title", "icon": icon}


# ------------------------------------------------------------------------- enhanced renderer

PANEL = {"background": CARD, "border": f"1px solid {BORDER}", "box-shadow": "none"}


def _style(**props):
    return [{k.replace("_", "-"): v} for k, v in props.items()]


def _mod(css):
    return {"style": css}


def _card_css(radius=16, top=None):
    accent = f" border-top: 2px solid {top};" if top else ""
    return (
        f"ha-card {{ border-radius: {radius}px; background: {CARD}; border: 1px solid {BORDER};"
        f"{accent} box-shadow: none; overflow: hidden; }}\n"
        f".card-header {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}\n"
    )


def _even_columns(n, most):
    """Most columns (<= ``most``) that split ``n`` cards into full rows, or None."""
    return next((c for c in range(min(most, n), 1, -1) if n % c == 0), None if n > 1 else 1)


def _masonry(cards, min_px):
    """Cards in balanced columns, each at its own height (no card is stretched to its
    neighbour's height, so short lists never show a block of empty space)."""
    css = (
        f"#root {{ display: block !important; columns: {min_px}px; column-gap: 10px; }}\n"
        "#root > * { display: block; break-inside: avoid; margin-bottom: 10px; }\n"
    )
    return {
        "type": "grid",
        "columns": min(4, max(1, len(cards))),
        "square": False,
        "card_mod": _mod(css),
        "cards": cards,
    }


def compact_list_css():
    """Entities card with a small header and tight rows."""
    return (
        f"ha-card {{ background:{CARD}; border:1px solid {BORDER}; border-radius:14px; box-shadow:none; }}\n"
        f".card-header {{ font-size: 15px !important; font-weight: 700 !important; color: {TEXT};"
        " padding: 12px 16px 2px !important; line-height: 1.3 !important; }\n"
        "#states { padding-top: 4px !important; padding-bottom: 8px !important; gap: 2px !important; }\n"
        "#states > * { margin: 0 !important; }\n"
    )


def process_list(lists):
    """All live values in ONE card: each group starts on a full-width labelled line and its
    values fill complete rows left to right, so uneven groups (23 / 4 / 4 values) leave no
    empty columns."""
    rows = []
    for title, items in lists:
        rows.append({"type": "section", "label": title})
        rows += _rows(items)
    return {
        "type": "entities",
        "state_color": True,
        "card_mod": _mod(
            compact_list_css()
            + "#states { display: grid !important; grid-template-columns: repeat(auto-fill,"
            " minmax(260px, 1fr)); column-gap: 32px; row-gap: 0 !important; }\n"
            "#states > :has(hui-section-row) { grid-column: 1 / -1; }\n"
        ),
        "entities": rows,
    }


def _group_label(title, accent):
    return {
        "type": "custom:button-card",
        "name": title,
        "show_icon": False,
        "tap_action": {"action": "none"},
        "styles": {
            "card": _style(
                background="transparent",
                border="none",
                border_left=f"3px solid {accent}",
                border_radius="0",
                box_shadow="none",
                padding="2px 0 2px 10px",
                margin_top="6px",
                cursor="default",
            ),
            "name": _style(justify_self="start", font_size="13px", font_weight=700, color=TEXT),
        },
    }


ENG_CELL = 330  # px, minimum width of one adjustment


def _flow_css(min_px):
    return (
        "#root { display: grid !important; grid-template-columns: repeat(auto-fill,"
        f" minmax({min_px}px, 1fr)) !important; gap: 6px 8px !important; }}\n"
    )


def engineering_flat(groups, writable):
    """Engineering adjustments as ONE flowing grid of groups. Each group is a labelled block
    whose adjustments fill complete rows; groups of one or two adjustments take two cells so
    two of them share a row (dense packing) instead of leaving half a row empty."""
    blocks, pairs = [], []
    for g in groups:
        accent, _native = ACCENT[g["key"]]
        tiles = []
        for i in g["items"]:
            editable = writable and not i["protected"] and i["entity"].startswith(CONTROL_DOMAINS)
            label = i["label"] + (
                " 🔒" if i["protected"] and i["entity"].startswith(CONTROL_DOMAINS) else ""
            )
            tile = _native_tile(i["entity"], label, g["key"], editable, inline=True)
            tile["card_mod"] = _row_mod(accent, editable, boxed=True)
            tiles.append(tile)
        if len(tiles) <= 2:
            pairs.append(len(blocks) + 1)
        blocks.append(
            {
                "type": "grid",
                "columns": 1,  # fallback where card-mod does not reach (phones)
                "square": False,
                "card_mod": _mod(
                    _flow_css(ENG_CELL) + "#root > :first-child { grid-column: 1 / -1; }\n"
                ),
                "cards": [_group_label(g["title"], accent)] + tiles,
            }
        )
    css = (
        _flow_css(ENG_CELL) + "#root { grid-auto-flow: row dense; row-gap: 10px !important; }\n"
        "#root > * { grid-column: 1 / -1; }\n"
    )
    if pairs:
        css += (
            ", ".join(f"#root > :nth-child({i})" for i in pairs) + " { grid-column: span 2; }\n"
            "@media (max-width: 1000px) { #root > * { grid-column: 1 / -1 !important; } }\n"
        )
    return {
        "type": "grid",
        "columns": 1,  # fallback where card-mod does not reach (phones)
        "square": False,
        "card_mod": _mod(css),
        "cards": blocks,
    }


def _grid(cards, min_px, spans=(), even=False):
    """Cards that wrap onto as many rows as the width needs; every row is filled (the cards of
    a shorter last row grow), so the page never shows an empty cell. ``spans`` (1-based) are
    twice as wide. Without card-mod the plain grid below still shows every card."""
    css = (
        "#root { display: flex !important; flex-wrap: wrap; gap: 10px !important; }\n"
        f"#root > * {{ flex: 1 1 {min_px}px; min-width: 0; }}\n"
    )
    wide, mid = _even_columns(len(cards), 4), _even_columns(len(cards), 2)
    if even and wide and mid:  # same-size rows (charts grow with their width)
        css = (
            "#root { display: grid !important; gap: 10px !important;"
            f" grid-template-columns: repeat({mid}, minmax(0, 1fr)) !important; }}\n"
            f"@media (min-width: 1500px) {{ #root {{ grid-template-columns: repeat({wide},"
            " minmax(0, 1fr)) !important; } }\n"
            "@media (max-width: 700px) { #root { grid-template-columns: 1fr !important; } }\n"
        )
    if spans:
        css += (
            ", ".join(f"#root > :nth-child({i})" for i in spans)
            + f" {{ flex: 2 1 {2 * min_px + 10}px; }}\n"
        )
    return {
        "type": "grid",
        "columns": min(4, max(1, len(cards))),
        "square": False,
        "card_mod": _mod(css),
        "cards": cards,
    }


def section_header(name, label):
    return {
        "type": "custom:button-card",
        "name": name,
        "label": label,
        "show_icon": False,
        "show_label": True,
        "tap_action": {"action": "none"},
        "styles": {
            "grid": _style(
                grid_template_areas='"n l"',
                grid_template_columns="auto 1fr",
                column_gap="12px",
                align_items="baseline",
            ),
            "card": _style(
                background="transparent",
                border="none",
                box_shadow="none",
                padding="14px 4px 0",
                cursor="default",
            ),
            "name": _style(justify_self="start", font_size="16px", font_weight=700, color=TEXT),
            "label": _style(justify_self="start", font_size="12px", color=MUTED),
        },
    }


def _pill_button(name, icon, tap, current=False, icon_color=MUTED):
    color = "#38bdf8"
    return {
        "type": "custom:button-card",
        "name": name,
        "icon": icon,
        "tap_action": tap,
        "styles": {
            "grid": _style(
                grid_template_areas='"i n"',
                grid_template_columns="auto auto",
                justify_content="center",
                column_gap="8px",
            ),
            "card": _style(
                border_radius="999px",
                padding="8px 14px",
                min_height="42px",
                background="rgba(56,189,248,.12)" if current else CARD,
                border=f"1px solid {'rgba(56,189,248,.45)' if current else BORDER}",
                box_shadow="none",
                **({"cursor": "default"} if current else {}),
            ),
            "name": _style(
                font_size="13px",
                font_weight=700 if current else 600,
                color=color if current else "#c3cfdb",
            ),
            "icon": _style(width="18px", color=color if current else icon_color),
        },
    }


GRAFANA_JS = """[[[
  const slug = %s, uid = %s;
  const w = window.open('about:blank', '_blank');
  hass.callWS({type: 'supervisor/api', endpoint: '/addons/' + slug + '/info', method: 'get'})
    .then(info => hass.callWS({type: 'supervisor/api', endpoint: '/ingress/session', method: 'post'})
      .then(s => {
        document.cookie = `ingress_session=${s.session};path=/api/hassio_ingress/;SameSite=Strict` +
          (location.protocol === 'https:' ? ';Secure' : '');
        const path = info.ingress_url.replace(/\\/?$/, '/') + 'd/' + uid;
        if (w) w.location.href = path; else window.location.href = path;
      }))
    .catch(() => { if (w) w.close(); window.location.href = '/' + slug; });
]]]"""


BACK_JS = "[[[ if (window.history.length > 1) window.history.back(); else window.location.assign('/'); ]]]"


def nav_row(record, grafana_panel, system=None):
    # "Back" returns to whatever page opened the machine (a building overview, a system, a
    # floor plan…), so the page fits any existing navigation without configuration.
    buttons = [
        _pill_button("Back", "mdi:arrow-left", {"action": "javascript", "javascript": BACK_JS})
    ]
    if system:  # (name, path) of the system page this machine is a tab of
        buttons.append(
            _pill_button(
                system[0], "mdi:sitemap", {"action": "navigate", "navigation_path": system[1]}
            )
        )
    url = record.get("dashboard_url") or ""
    if url.startswith("/"):
        buttons.append(
            _pill_button(
                record.get("location") or "Original view",
                "mdi:office-building",
                {"action": "navigate", "navigation_path": url},
            )
        )
    buttons.append(_pill_button(record["name"], "mdi:pipe", {"action": "none"}, current=True))
    if grafana_panel:
        uid = "bms-" + record["id"].replace("_", "-")
        buttons.append(
            _pill_button(
                "Grafana trends",
                "mdi:chart-line",
                {
                    "action": "javascript",
                    "javascript": GRAFANA_JS % (json.dumps(grafana_panel), json.dumps(uid)),
                },
            )
        )
    return {"type": "horizontal-stack", "cards": buttons}


BANNER_CSS = f""".h {{ padding: 20px 22px 22px; color: {TEXT}; text-align: left; }}
.h-top {{ display: flex; justify-content: space-between; align-items: center; gap: 14px; flex-wrap: wrap; }}
.h-title {{ font-size: 26px; font-weight: 700; letter-spacing: -.01em; line-height: 1.1; }}
.h-sub {{ font-size: 13px; color: {MUTED}; margin-top: 5px; }}
.pill {{ display: inline-flex; align-items: center; gap: 8px; border-radius: 999px; padding: 7px 14px; font-size: 13px; font-weight: 600; border: 1px solid; }}
.pill i {{ width: 8px; height: 8px; border-radius: 50%; background: currentColor; }}
.pill.ok {{ color: {OK}; border-color: rgba(52,211,153,.40); background: rgba(52,211,153,.08); }}
.pill.warn {{ color: {WARN}; border-color: rgba(251,191,36,.45); background: rgba(251,191,36,.08); }}
.pill.bad {{ color: {BAD}; border-color: rgba(248,113,113,.55); background: rgba(248,113,113,.10); animation: bPulse 1.2s ease-in-out infinite alternate; }}
@keyframes bPulse {{ from {{ box-shadow: 0 0 0 rgba(248,113,113,0); }} to {{ box-shadow: 0 0 22px rgba(248,113,113,.35); }} }}
.modes {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }}
.m {{ display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: {MUTED}; padding: 6px 12px; border-radius: 999px; background: {INNER}; border: 1px solid {INNER_BORDER}; }}
.m b {{ color: {TEXT}; font-weight: 600; }}
.m i {{ width: 7px; height: 7px; border-radius: 50%; }}
.kg {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px; }}
.k {{ flex: 1 1 120px; background: {INNER}; border: 1px solid {INNER_BORDER}; border-radius: 10px; padding: 14px 14px 12px; }}
.k-l {{ font-size: 12px; color: {MUTED}; font-weight: 600; }}
.k-v {{ font-size: 30px; font-weight: 700; line-height: 1.1; margin-top: 6px; letter-spacing: -.01em; font-variant-numeric: tabular-nums; }}
.k-v small {{ font-size: 14px; font-weight: 600; color: {MUTED}; margin-left: 4px; letter-spacing: 0; }}
@media (prefers-reduced-motion: reduce) {{ .pill.bad {{ animation: none; }} }}
"""

BANNER_JS = """[[[
  const B = %s;
  const st = e => states[e] ? states[e].state : undefined;
  const on = e => st(e) === 'on';
  const n = e => { const v = parseFloat(st(e)); return Number.isNaN(v) ? null : v; };
  const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const t = e => { const s = st(e); return (!s || ['unknown', 'unavailable'].includes(s)) ? '\\u2014' : esc(s); };
  const heat = (v, lo, hi, l) => v === null ? '%s' :
    'hsl(' + Math.round(200 - 200 * Math.max(0, Math.min(1, (v - lo) / (hi - lo)))) + ',85%%,' + l + '%%)';
  const offline = B.offline ? st(B.offline) !== 'off' : false;
  const specific = B.specific.filter(on).length;
  const alarms = specific > 0 ? specific : (B.general.some(on) ? 1 : 0);
  const manual = B.manual ? on(B.manual) : false;
  const cls = offline ? 'bad' : (alarms ? 'bad' : (manual ? 'warn' : 'ok'));
  const txt = offline ? 'Controller offline' : (alarms ? alarms + ' ' + (alarms > 1 ? (B.words || 'active alarms') : (B.word || 'active alarm')) :
    (manual ? 'Manual mode' : 'All normal'));
  const chip = c => {
    let value, good;
    if (c.on === 'text') { value = t(c.e); good = st(c.e) === c.good; }
    else if (c.on === null) { const v = n(c.e); value = v === null ? '\\u2014' : Math.round(v); good = v !== null; }
    else { const s = st(c.e); value = s === 'on' ? c.on : (s === 'off' ? c.off : '\\u2014'); good = s === c.good; }
    return `<div class="m"><i style="background:${good ? '%s' : '#4b5d70'}"></i>${esc(c.l)} <b>${value}</b></div>`;
  };
  const kpi = k => {
    const v = n(k.e);
    const raw = t(k.e);
    const val = v === null ? raw : (Math.abs(v) >= 100 || Number.isInteger(v) ? v.toFixed(Number.isInteger(v) ? 0 : 1) : v.toFixed(1));
    const color = k.c === 'heat' ? heat(v, 70, 180, 68) : (k.c === 'air' ? heat(v, 40, 100, 68) : k.c);
    return `<div class="k"><div class="k-l">${esc(k.l)}</div><div class="k-v" style="color:${color}">${val}<small>${esc(k.u)}</small></div></div>`;
  };
  return `<div class="h"><div class="h-top"><div><div class="h-title">${esc(B.title)}</div>
    <div class="h-sub">${esc(B.sub)}${B.status ? ' \\u00b7 ' + (offline ? 'COMMS LOST' : t(B.status)) : ''}</div></div>
    <div class="pill ${cls}"><i></i>${txt}</div></div>
    ${B.chips.length ? '<div class="modes">' + B.chips.map(chip).join('') + '</div>' : ''}
    ${B.kpis.length ? '<div class="kg">' + B.kpis.map(kpi).join('') + '</div>' : ''}</div>`;
]]]"""


def banner(model):
    m = model
    data = {
        "title": m["title"],
        "sub": m["subtitle"],
        "status": m["status"],
        "offline": m["offline"],
        "general": m["general"],
        "specific": m["specific"],
        "manual": m["manual"],
        "chips": [
            {"l": label, "e": e, "on": on, "off": off, "good": good}
            for label, e, on, off, good in m["chips"]
        ],
        "kpis": [
            {"l": k["label"], "e": k["entity"], "u": k["unit"], "c": k["color"]} for k in m["kpis"]
        ],
    }
    if m.get("word"):
        data["word"], data["words"] = m["word"]
    watched = sorted(
        {x for x in [m["status"], m["offline"], m["manual"], *m["general"], *m["specific"]] if x}
        | {c[1] for c in m["chips"]}
        | {k["entity"] for k in m["kpis"]}
    )
    return {
        "type": "custom:button-card",
        "show_name": False,
        "show_icon": False,
        "show_state": False,
        "tap_action": {"action": "none"},
        "triggers_update": watched,
        "custom_fields": {"head": BANNER_JS % (json.dumps(data), MUTED, OK)},
        "styles": {
            "grid": _style(grid_template_areas='"head"', grid_template_columns="1fr"),
            "card": _style(
                padding=0,
                border_radius="16px",
                background=CARD,
                border=f"1px solid {BORDER}",
                box_shadow="none",
                overflow="hidden",
                cursor="default",
            ),
            "custom_fields": {"head": _style(width="100%")},
        },
        "extra_styles": BANNER_CSS,
    }


def _value_card(eid, label, icon_color, show_state=True):
    return {
        "grid": _style(
            grid_template_areas='"n i" "s i"',
            grid_template_columns="1fr auto",
            grid_template_rows="min-content min-content",
            row_gap="6px",
        ),
        "card": _style(
            border_radius="16px",
            padding="16px 18px",
            min_height="96px",
            background=CARD,
            border=f"1px solid {BORDER}",
            box_shadow="none",
        ),
        "icon": _style(width="30px", color=icon_color, justify_self="end", align_self="center"),
        "name": _style(justify_self="start", color=MUTED, font_size="13px", font_weight=600),
        "state": _style(justify_self="start", color=TEXT, font_size="22px", font_weight=700),
    }


# Steppers accumulate presses in the browser and send ONE set_value after a short pause.
# Controllers that write slowly (a Modbus struct write + read-back takes ~3-4 s) used to
# get one write per press, each computed from the not-yet-updated state: fast presses
# did not add up and queued writes landed late, so the value "jumped back".
# The pending target is shown dimmed in the control card itself (PENDING_*_JS) until the
# entity reports it (PENDING_HOLD_MS after the write returns); only a failed write
# raises a toast.
#
# The − / + buttons are HTML rendered by the control card itself, with a click handler.
# They must NOT be nested cards with a JS tap_action: button-card evaluates every
# [[[ ]]] template inside a nested card's config when the PARENT renders, so the
# action code ran on each render (writing the current value) and never on a press.
# How long a sent value is shown (and used as the base of further presses) while the
# controller has not reported it yet, counted from when the write call returns.
PENDING_HOLD_MS = 45000
STEP_HTML_JS = (
    "[[[ if (!entity) return ''; const card = this, id = entity.entity_id, sign = %d; "
    "const go = (ev) => { ev.stopPropagation(); ev.preventDefault(); "
    "const h = card._hass || hass; const s = h.states[id]; if (!s) return; "
    "const P = (window.__bmsStep = window.__bmsStep || {}); const p = P[id]; "
    # button-card's shouldUpdate ignores a bare requestUpdate(); naming a property it
    # watches (_spinnerActive, value unchanged) makes it re-render the state text.
    "const ref = () => card.requestUpdate('_spinnerActive', !card._spinnerActive); "
    "const st = parseFloat(s.attributes.step) || 1; "
    "const base = (p && Date.now() - p.t < %d) ? p.v : parseFloat(s.state); "
    "if (Number.isNaN(base)) return; let v = +(base + sign * st).toFixed(6); "
    "const lo = parseFloat(s.attributes.min), hi = parseFloat(s.attributes.max); "
    "if (!Number.isNaN(lo)) v = Math.max(lo, v); if (!Number.isNaN(hi)) v = Math.min(hi, v); "
    "if (p) clearTimeout(p.h); "
    "const e = {v: v, t: Date.now(), sent: false}; "
    "e.h = setTimeout(() => { e.sent = true; e.t = Date.now(); "
    "(card._hass || h).callService(id.split('.')[0], 'set_value', {entity_id: id, value: v})"
    # The hold window restarts when the write call returns: a slow controller can take
    # 20 s to accept the write and report the new value back.
    ".then(() => { e.t = Date.now(); ref(); setTimeout(ref, %d); })"
    ".catch((err) => { if (P[id] === e) delete P[id]; ref(); "
    "card.dispatchEvent(new CustomEvent('hass-notification', {detail: {message: "
    "(s.attributes.friendly_name || id) + ': ' + ((err && err.message) || 'write failed')}, "
    "bubbles: true, composed: true})); }); "
    "setTimeout(ref, %d); }, %d); "
    "P[id] = e; ref(); }; "
    'return html`<div role="button" title="%s" @click=${go} style="%s">'
    '<ha-icon icon="%s" style="width: 22px; color: %s;"></ha-icon></div>`; ]]]'
)
STEP_DEBOUNCE_MS = 1200
# Pending target of this card's entity, dropped once the entity reports it (after the
# write) or PENDING_HOLD_MS later. Shared by the state text and its dimmed style.
_PENDING = (
    "const P = window.__bmsStep || {}; const id = entity ? entity.entity_id : ''; let q = P[id]; "
    "if (q && ((q.sent && Math.abs(parseFloat(entity.state) - q.v) < 1e-6) "
    "|| Date.now() - q.t > %d)) { delete P[id]; q = undefined; } " % PENDING_HOLD_MS
)
PENDING_STATE_JS = (
    "[[[ if (!entity) return '\u2014'; "
    + _PENDING
    + "const f = (x) => (hass.formatEntityState ? hass.formatEntityState(entity, String(x)) "
    ": x + (entity.attributes.unit_of_measurement ? ' ' + entity.attributes.unit_of_measurement : '')); "
    "return q ? f(q.v) + ' \u2026' : f(entity.state); ]]]"
)
PENDING_OPACITY_JS = "[[[ " + _PENDING + "return q ? '0.55' : '1'; ]]]"


def _stepper(sign, color):
    """Custom-field template of one − / + button of a number control."""
    style = (
        "display: flex; align-items: center; justify-content: center; box-sizing: border-box;"
        f" width: 44px; height: 64px; border-radius: 12px; background: #0b1219;"
        f" border: 1px solid {color}55; cursor: pointer; user-select: none; pointer-events: auto;"
    )
    return STEP_HTML_JS % (
        -1 if sign < 0 else 1,
        PENDING_HOLD_MS,
        PENDING_HOLD_MS + 500,
        PENDING_HOLD_MS + 500,
        STEP_DEBOUNCE_MS,
        "Decrease" if sign < 0 else "Increase",
        style,
        "mdi:minus" if sign < 0 else "mdi:plus",
        color,
    )


ICONS = {
    "setpoint": "mdi:thermometer-water",
    "valve": "mdi:valve",
    "pump": "mdi:pump",
    "fan": "mdi:fan",
    "limits": "mdi:power",
    "other": "mdi:tune",
}


def control_card(control, writable):
    """(card, wide) of one operator control in the enhanced style."""
    eid, label, group = control["entity"], control["label"], control["group"]
    accent = ACCENT[group][0]
    icon = "mdi:power" if label == "System enable" else ICONS.get(group, "mdi:tune")
    if eid.startswith(TOGGLE_DOMAINS):
        card = {
            "type": "custom:button-card",
            "entity": eid,
            "name": label,
            "icon": icon,
            "show_state": True,
            "state_display": "[[[ if (!entity) return '\u2014'; return entity.state === 'on' ? 'On' : (entity.state === 'off' ? 'Off' : entity.state); ]]]",
            "tap_action": {"action": "toggle"} if writable else {"action": "more-info"},
            **({"confirmation": {"text": f"Change {label}?"}} if writable else {}),
            "styles": _value_card(eid, label, accent),
            "state": [
                {
                    "value": "on",
                    "styles": {
                        "card": _style(
                            border=f"1px solid {accent}",
                            background=f"linear-gradient(145deg, {accent}1f, {CARD} 70%)",
                        ),
                        "icon": _style(color=accent),
                        "state": _style(color=accent),
                    },
                },
                {
                    "value": "off",
                    "styles": {"icon": _style(color="#64748b"), "state": _style(color=MUTED)},
                },
            ],
        }
        return card, False
    card = {
        "type": "custom:button-card",
        "entity": eid,
        "name": label,
        "icon": icon,
        "show_state": True,
        "tap_action": {"action": "more-info"},
        "styles": _value_card(eid, label, accent),
    }
    if writable and eid.startswith(NUMBER_DOMAINS):
        # One button-card whose own grid holds "- value +": no nested grid card and no
        # card-mod, so the layout cannot collapse into equal narrow cells.
        styles = card["styles"]
        styles["card"] += _style(border=f"1px solid {accent}66", padding="14px 12px")
        styles["grid"] = _style(
            grid_template_areas='"minus n plus" "minus s plus"',
            grid_template_columns="44px minmax(0, 1fr) 44px",
            grid_template_rows="min-content min-content",
            column_gap="12px",
            row_gap="6px",
        )
        styles["name"] += _style(justify_self="center", text_align="center")
        styles["state"] += _style(justify_self="center", opacity=PENDING_OPACITY_JS)
        styles["custom_fields"] = {
            "minus": _style(align_self="center"),
            "plus": _style(align_self="center"),
        }
        card.update(
            show_icon=False,
            state_display=PENDING_STATE_JS,
            # The − / + handle the presses; a tap elsewhere on the card does nothing,
            # so a press that misses a button cannot open a dialog over the control.
            tap_action={"action": "none"},
            custom_fields={"minus": _stepper(-1, accent), "plus": _stepper(1, accent)},
        )
        return card, True
    return card, False


def _row_mod(accent, editable, boxed=False):
    if boxed and not editable:  # read-only cell of a flowing grid: plain panel, no tint
        return _mod(
            f"ha-card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px;"
            " box-shadow: none; }\n"
        )
    if editable:
        css = (
            f"ha-card {{ background: {accent}14; border: 1px solid {accent}59; border-radius: 12px;"
            " box-shadow: none; }\n"
        )
    else:
        css = "ha-card { background: transparent; border: 1px solid transparent; box-shadow: none; }\n"
    return _mod(css)


def engineering_card(group, writable):
    accent, _native = ACCENT[group["key"]]
    rows = []
    for i in group["items"]:
        editable = writable and not i["protected"] and i["entity"].startswith(CONTROL_DOMAINS)
        label = i["label"] + (
            " 🔒" if i["protected"] and i["entity"].startswith(CONTROL_DOMAINS) else ""
        )
        tile = _native_tile(i["entity"], label, group["key"], editable, inline=True)
        tile["card_mod"] = _row_mod(accent, editable)
        rows.append(tile)
    return {
        "type": "vertical-stack",
        "title": group["title"],
        "card_mod": _mod(
            f":host {{ display: block; background: {CARD}; border: 1px solid {BORDER};"
            f" border-top: 2px solid {accent}; border-radius: 16px; padding: 4px 10px 10px; }}\n"
            f"h1.card-header {{ font-size: 15px !important; font-weight: 700 !important; color: {TEXT};"
            " padding: 12px 6px 6px !important; margin: 0 !important; line-height: 1.3 !important; }\n"
            "#root { gap: 4px !important; align-content: start; }\n"
        ),
        "cards": rows,
    }


CURVE_JS = """[[[
const P = %s;
const N = (e, d) => { const v = parseFloat(e && states[e] ? states[e].state : NaN); return isFinite(v) ? v : d; };
const oc = N(P.oc, 30), ow = N(P.ow, 60), sc = N(P.sc, 180), sw = N(P.sw, 120);
const onp = N(P.on, null), offp = N(P.off, null), oat = N(P.oat, null), sp = N(P.sp, null);
const auto = P.autoE ? (states[P.autoE] && states[P.autoE].state === P.autoOn) : true;
const lo = Math.min(sc, sw, sp === null ? sc : sp), hi = Math.max(sc, sw, sp === null ? sc : sp);
const ymin = Math.floor((lo - 15) / 10) * 10, ymax = Math.ceil((hi + 15) / 10) * 10;
const ystep = (ymax - ymin) > 80 ? 20 : 10;
const X0 = 70, X1 = 960, Y0 = 290, Y1 = 66, xmin = -10, xmax = 80;
const H = 'paint-order="stroke" stroke="%s" stroke-width="5" stroke-linejoin="round"';
const X = t => X0 + (Math.min(Math.max(t, xmin), xmax) - xmin) / (xmax - xmin) * (X1 - X0);
const Y = v => Y0 - (Math.min(Math.max(v, ymin), ymax) - ymin) / (ymax - ymin) * (Y0 - Y1);
const MUT = '%s';
let s = `<svg viewBox="0 0 1000 340" xmlns="http://www.w3.org/2000/svg" style="display:block;font-family:inherit">`;
s += `<text x="22" y="30" fill="%s" font-size="18" font-weight="800">Outdoor air reset curve</text>`;
s += `<text x="22" y="46" fill="${MUT}" font-size="11">${auto ? 'Auto reset active' : 'MANUAL MODE \\u2014 curve not applied'}</text>`;
for (let t = 0; t <= 80; t += 10) s += `<line x1="${X(t)}" y1="${Y1}" x2="${X(t)}" y2="${Y0}" stroke="%s"/><text x="${X(t)}" y="${Y0 + 18}" text-anchor="middle" fill="${MUT}" font-size="11">${t}\\u00b0F</text>`;
for (let v = Math.ceil(ymin / ystep) * ystep; v <= ymax; v += ystep) s += `<line x1="${X0}" y1="${Y(v)}" x2="${X1}" y2="${Y(v)}" stroke="%s"/><text x="${X0 - 8}" y="${Y(v) + 4}" text-anchor="end" fill="${MUT}" font-size="11">${v}</text>`;
if (onp !== null) {
  s += `<rect x="${X(xmin)}" y="${Y1}" width="${X(onp) - X(xmin)}" height="${Y0 - Y1}" fill="#fb923c" fill-opacity=".06"/>`;
  s += `<line x1="${X(onp)}" y1="${Y1}" x2="${X(onp)}" y2="${Y0}" stroke="#38bdf8" stroke-dasharray="5 5"/><text ${H} x="${X(onp) - 4}" y="${Y1 + 12}" text-anchor="end" fill="#38bdf8" font-size="11" font-weight="700">ON \\u2264${onp}</text>`;
}
if (offp !== null) s += `<line x1="${X(offp)}" y1="${Y1}" x2="${X(offp)}" y2="${Y0}" stroke="#94a3b8" stroke-dasharray="5 5"/><text ${H} x="${X(offp) + 4}" y="${Y1 + 12}" fill="#94a3b8" font-size="11" font-weight="700">OFF \\u2265${offp}</text>`;
s += `<path d="M${X(xmin)} ${Y(sc)} H${X(oc)} L${X(ow)} ${Y(sw)} H${X(xmax)}" stroke="#a3e635" stroke-width="3.5" fill="none" opacity="${auto ? 1 : .35}"/>`;
s += `<circle cx="${X(oc)}" cy="${Y(sc)}" r="5" fill="#a3e635"/><text ${H} x="${X(oc) + 8}" y="${Y(sc) - 8}" fill="#a3e635" font-size="11">${oc}\\u00b0F \\u2192 ${sc}\\u00b0F</text>`;
s += `<circle cx="${X(ow)}" cy="${Y(sw)}" r="5" fill="#a3e635"/><text ${H} x="${X(ow) + 8}" y="${Y(sw) + 18}" fill="#a3e635" font-size="11">${ow}\\u00b0F \\u2192 ${sw}\\u00b0F</text>`;
if (oat !== null && sp !== null) {
  s += `<line x1="${X(oat)}" y1="${Y0}" x2="${X(oat)}" y2="${Y(sp)}" stroke="#fb923c" stroke-dasharray="3 3"/>`;
  s += `<circle cx="${X(oat)}" cy="${Y(sp)}" r="8" fill="#fb923c" stroke="%s" stroke-width="3"><animate attributeName="r" values="7;10;7" dur="2s" repeatCount="indefinite"/></circle>`;
  s += `<text ${H} x="${X(oat)}" y="${Y(sp) - 14}" text-anchor="middle" fill="#fb923c" font-size="12" font-weight="800">Now: ${oat}\\u00b0F \\u2192 ${sp}\\u00b0F</text>`;
}
return s + `</svg>`;
]]]"""


def curve_card(curve):
    return {
        "type": "custom:button-card",
        "show_name": False,
        "show_icon": False,
        "show_state": False,
        "tap_action": {"action": "none"},
        "triggers_update": sorted(v for k, v in curve.items() if isinstance(v, str) and "." in v),
        "styles": {
            "card": _style(
                padding=0, background=CARD, border=f"1px solid {BORDER}", border_radius="16px"
            ),
            "grid": _style(grid_template_areas='"svg"'),
            "custom_fields": {"svg": _style(width="100%")},
        },
        "custom_fields": {
            "svg": CURVE_JS % (json.dumps(curve), CARD, MUTED, TEXT, BORDER, BORDER, CARD)
        },
    }


def _mode_label(locked, writable):
    if locked:
        return "Locked: commissioning or maintenance, values read only"
    if not writable:
        return "Read only: operable controls are off in the integration options"
    return "Changes are written at once · limits, trips and safeties stay read only"


def framed(drawing_card):
    """The drawing with the frame of the enhanced page, unless it brings its own style."""
    return {
        **drawing_card,
        "card_mod": drawing_card.get("card_mod")
        or _mod(
            f"ha-card {{ background: #0d151d; border: 1px solid {BORDER}; border-radius: 16px;"
            " overflow: hidden; box-shadow: none; padding: 0; }"
        ),
    }


def enhanced_cards(model, record, drawing_card, grafana_panel, locked, config_cards, system=None):
    m = model
    wr = m["writable"]
    cards = [nav_row(record, grafana_panel, system), banner(m)]
    cards.append(drawing_card)
    if m["controls"]:
        cards.append(section_header("Operator controls", _mode_label(locked, wr)))
        built, spans = [], []
        for i, c in enumerate(m["controls"], 1):
            card, wide = control_card(c, wr)
            built.append(card)
            if wide:
                spans.append(i)
        cards.append(_grid(built, 210, spans))
    list_mod = _mod(compact_list_css())
    if m["lists"]:
        cards.append(section_header("Process & pumps", "Live values"))
        cards.append(process_list(m["lists"]))
    if m["trends"]:
        cards.append(
            section_header("24-hour trends", ", ".join(t for t, _ in m["trends"]).capitalize())
        )
        cards.append(
            _grid(
                [
                    {
                        "type": "history-graph",
                        "title": t,
                        "hours_to_show": 24,
                        "card_mod": _mod(_card_css()),
                        "entities": _rows(items),
                    }
                    for t, items in m["trends"]
                ],
                320,
                even=True,
            )
        )
    if m["groups"]:
        cards.append(
            section_header(
                "Engineering adjustments",
                ", ".join(g["title"] for g in m["groups"]).capitalize(),
            )
        )
        cards.append(engineering_flat(m["groups"], wr))
    if m["curve"]:
        cards.append(curve_card(m["curve"]))
    if m["alarms"] or m["actions"]:
        cards.append(section_header("Alarms", "Active conditions and history"))
        pair = []
        if m["alarms"]:
            pair.append(
                {
                    "type": "entities",
                    "title": "Active conditions",
                    "state_color": True,
                    "card_mod": list_mod,
                    "entities": _rows(m["alarms"]),
                }
            )
        if m["logbook"]:
            pair.append(
                {
                    "type": "logbook",
                    "title": "Alarm and event history",
                    "hours_to_show": 72,
                    "target": {"entity_id": m["logbook"]},
                    "card_mod": list_mod,
                }
            )
        if pair:
            cards.append(_grid(pair, 380))
        if wr:
            for eid, label in m["actions"]:
                cards.append(
                    {
                        "type": "custom:button-card",
                        "entity": eid,
                        "name": label,
                        "icon": "mdi:alarm-light-off",
                        "show_state": False,
                        "tap_action": {
                            "action": "call-service",
                            "service": "button.press",
                            "service_data": {"entity_id": eid},
                        },
                        "confirmation": {"text": f"{label}: press now?"},
                        "styles": {
                            "grid": _style(
                                grid_template_areas='"i n"',
                                grid_template_columns="auto auto",
                                justify_content="center",
                                column_gap="10px",
                            ),
                            "card": _style(
                                border_radius="999px",
                                min_height="46px",
                                padding="8px 18px",
                                background=CARD,
                                border=f"1px solid {BORDER}",
                                box_shadow="none",
                            ),
                            "icon": _style(width="20px", color=BAD),
                            "name": _style(font_size="14px", font_weight=600, color=TEXT),
                        },
                    }
                )
    if config_cards:
        cards.append(section_header("Configuration", "Identity, point map, checklist and sequence"))
        cards += [{**c, "card_mod": list_mod} for c in config_cards]
    return cards


ABBREV = {"min": "minimum", "max": "maximum", "sp": "setpoint", "oa": "outdoor", "oat": "outdoor"}


def _words(label):
    words = re.findall(r"[a-z0-9]+", label.lower())
    return {ABBREV.get(w, w) for w in words} - {"steam", "air", "temperature", "temp"}


def adjustable_labels(controls, sections):
    labels = [c["label"] for c in controls]
    labels += [label for items in (sections.get("settings") or {}).values() for _e, label in items]
    labels += [label for _e, label in sections.get("protected", [])]
    return labels


def _readback(label, writable_words):
    """A read-only value that only repeats an adjustable one ('Min Supply SP' beside
    'Minimum Supply Setpoint') is shown once, with the control."""
    words = _words(label)
    return len(words) >= 2 and any(words <= w and len(w - words) <= 1 for w in writable_words)


def system_cards(system, members, overview_card, connections, health, problems, values, url_path):
    """Enhanced overview of a system: navigation to every member, a banner with each member's
    health and key values, the animated overview drawing and the confirmed connections."""
    nav = [_pill_button("Home", "mdi:home-city", {"action": "navigate", "navigation_path": "/"})]
    nav.append(_pill_button(system["name"], "mdi:sitemap", {"action": "none"}, current=True))
    for record, _template in members:
        nav.append(
            _pill_button(
                record["name"],
                "mdi:pipe",
                {"action": "navigate", "navigation_path": f"/{url_path}/{record['id']}"},
            )
        )
    chips = [
        (record["name"], health[record["id"]], "text", None, "ok")
        for record, _t in members
        if record["id"] in health
    ]
    kpis = []
    for record, _t in members:
        for label, entity, unit in values.get(record["id"], [])[:2]:
            kpis.append(
                {
                    "entity": entity,
                    "label": f"{record['name']} · {label}",
                    "unit": unit or "",
                    "color": TEXT,
                }
            )
    linked = len(connections)
    model = {
        "title": system["name"],
        "subtitle": f"System overview · {len(members)} equipment · "
        + (f"{linked} confirmed connection{'s' if linked != 1 else ''}" if linked else "grouped"),
        "status": None,
        "offline": None,
        "general": [],
        "specific": [problems[r["id"]] for r, _t in members if r["id"] in problems],
        "manual": None,
        "chips": chips,
        "kpis": kpis[:8],
        "word": ("equipment with findings", "equipment with findings"),
    }
    drawing = dict(overview_card)
    drawing["card_mod"] = _mod(
        f"ha-card {{ background: #0d151d; border: 1px solid {BORDER}; border-radius: 16px;"
        " overflow: hidden; box-shadow: none; padding: 0; }"
    )
    cards = [{"type": "horizontal-stack", "cards": nav}, banner(model), drawing]
    if connections:
        cards.append(section_header("Connections", "Confirmed port to port"))
        cards.append(
            {
                "type": "markdown",
                "content": "\n".join(f"- {row}" for row in connections),
                "card_mod": _mod(
                    f"ha-card {{ background:{CARD}; border:1px solid {BORDER}; border-radius:14px;"
                    " box-shadow:none; }"
                ),
            }
        )
    return cards
