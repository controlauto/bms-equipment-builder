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
HX = "custom:bms-hx-isometric-card"
CARDS = (AHU, HX)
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
    "EA_DAMPER": "ea",
    "FILTER_DP": "filter",
    "DUCT_STATIC": "static",
    "DUCT_STATIC_SP": "staticSp",
    "SF_PROOF": "proof",
    "SF_CMD": "command",
    "RF_PROOF": "rfProof",
    "RF_CMD": "rfCommand",
    "VFD_SPEED": "speed",
}
# Outputs whose Auto/Manual state is shown: place on the drawing -> points that show the output.
AHU_OUTPUTS = {
    "oa": ("OA_DAMPER",),
    "ra": ("RA_DAMPER",),
    "heat": ("HTG_VALVE_CMD",),
    "cool": ("CLG_VALVE_CMD",),
    "ea": ("EA_DAMPER",),
    "rf": ("RF_CMD", "RF_PROOF"),
    "fan": ("SF_CMD", "SF_PROOF"),
}
HX_POINTS = {
    "SWT": "supply",
    "RWT": "ret",
    "WATER_SP": "sp",
    "VALVE_CMD": "valve",
    "VALVE_FB": "valveFb",
    "PUMP_A_CMD": "aCommand",
    "PUMP_A_PROOF": "aProof",
    "PUMP_A_AMPS": "aAmps",
    "PUMP_B_CMD": "bCommand",
    "PUMP_B_PROOF": "bProof",
    "PUMP_B_AMPS": "bAmps",
    "WATER_DP": "dp",
    "LEAD": "lead",
    "OAT": "outdoor",
}
HX_OUTPUTS = {
    "valve": ("VALVE_CMD", "VALVE_FB"),
    "a": ("PUMP_A_CMD", "PUMP_A_PROOF"),
    "b": ("PUMP_B_CMD", "PUMP_B_PROOF"),
}
SAFETIES = {"FREEZE_TRIP": "Freeze trip", "STATIC_LIMIT": "High static trip"}
HX_SAFETIES = {"HIGH_TEMP_TRIP": "High temperature trip"}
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


def _says(entity, info, pattern):
    """The entity's ID or name says it: 'sensor.u1_hot_deck_output', 'Unit 1 Hot Deck Output'."""
    if not entity:
        return False
    text = f"{entity.split('.', 1)[1]} {(info.get(entity) or {}).get('name') or ''}"
    return bool(re.search(pattern, re.sub(r"[_\W]+", " ", text), re.I))


def dual_deck(bindings, info):
    """A dual deck unit names its valves so: one hot deck and one cold deck.

    The mapped heating valve may be the unit's preheat valve; the hot deck then has its own.
    """
    return _says(bindings.get("CLG_VALVE_CMD"), info, r"\bcold deck\b") and (
        _says(bindings.get("HTG_VALVE_CMD"), info, r"\bhot deck\b")
        or "hot" in _found(bindings, info)
    )


def siblings(bindings):
    """Entities named like a mapped one that complete the drawing: {place: [entity IDs]}.

    Only the name of the mapped entity is changed (hot deck -> preheat, valve 1 -> valve 2), so a
    match belongs to the same controller. An ID that does not exist in Home Assistant is ignored.
    """
    out = {}
    hot = bindings.get("HTG_VALVE_CMD") or ""
    if "preheat" in hot:
        hot = hot.replace("preheat", "hot_deck")
        out["hot"] = [hot]
    elif "hot_deck" in hot:
        out["pre"] = [hot.replace("hot_deck", "preheat")]
    if "hot_deck" in hot:
        stem = hot[: hot.index("hot_deck") + len("hot_deck")]
        out["hotTemp"] = [
            stem + end for end in ("_t_degf", "_t_degc", "_temperature", "_temp", "_t")
        ]
    outdoor = bindings.get("OA_DAMPER") or ""
    if re.search(r"_oad(?![a-z0-9])", outdoor) and "_min_oad" not in outdoor:
        out["minOa"] = [re.sub(r"_oad(?![a-z0-9])", "_min_oad", outdoor)]
    valve = bindings.get("VALVE_CMD") or bindings.get("VALVE_FB") or ""
    for first, second in (("valve_1", "valve_2"), ("valve_a", "valve_b")):
        if re.search(first + r"(?![a-z0-9])", valve):
            out["valve1"] = [valve]
            out["valve2"] = [re.sub(first + r"(?![a-z0-9])", second, valve)]
    if "valve_total" in valve:  # the sum of two valves: each one has its own reading
        for n in ("1", "2"):
            out["valve" + n] = [
                valve.replace("valve_total", name)
                for name in (f"steam_valve_{n}", f"valve_{n}_command", f"valve_{n}")
            ]
    return out


def _found(bindings, info):
    """The siblings that exist: {place: entity ID}."""
    return {
        place: next(e for e in options if e in info)
        for place, options in siblings(bindings).items()
        if any(e in info for e in options)
    }


def _base(record, template, bindings, model, sections, sensors, points, outputs, safeties):
    """What every isometric card needs: entities, alarms, output modes and the points left over."""
    entities = {key: bindings[tag] for tag, key in points.items() if bindings.get(tag)}
    if model.get("status"):
        entities["status"] = model["status"]
    override = _flag(_curated(sections), r"override.*\bactive")
    if override:
        entities["override"] = override
    alarms = model.get("alarms") or []
    offline = next((e for e, label in alarms if OFFLINE.search(label)), None)
    if offline:
        entities["offline"] = offline
    trips = [(bindings[t], label) for t, label in safeties.items() if bindings.get(t)]
    listed = {e for e, _label in trips}
    trips += [(e, label) for e, label in alarms if e not in listed and e != offline]

    modes = {}
    for link in overrides.links(record, sensors or {}, set(bindings.values())):
        for key, tags in outputs.items():
            if key not in modes and any(bindings.get(t) in link["entities"] for t in tags):
                modes[key] = link["mode_entity"]
                break
    placed = {bindings[t] for t in points if bindings.get(t)}
    extra = [
        {"entity": bindings[p["tag"]], "label": p["label"]}
        for p in template["points"]
        if bindings.get(p["tag"]) and p["tag"] not in points and p["tag"] not in safeties
    ]
    return {
        "title": record["name"],
        "entities": entities,
        "modes": modes,
        "alarms": [{"entity": e, "label": label} for e, label in trips],
        "extra": [e for e in extra if e["entity"] not in placed],
    }


def ahu_card(record, template, bindings, model, sections, info, sensors):
    """Configuration of the isometric card for one air handling unit.

    The drawing follows the machine: a coil, a damper or a return fan is drawn only when its
    point is mapped, and a unit with a hot and a cold deck gets the dual deck drawing.
    """
    dual = dual_deck(bindings, info)
    points = {
        tag: key
        for tag, key in AHU_POINTS.items()
        # the dual deck drawing has no place for the duct pressure: it is listed under it
        if not (dual and key in ("static", "staticSp"))
    }
    card = _base(
        record, template, bindings, model, sections, sensors, points, AHU_OUTPUTS, SAFETIES
    )
    entities = card["entities"]
    curated = _curated(sections)
    economizer = _flag(curated, r"economi[sz]er.*\bactive")
    if economizer:
        entities["economizer"] = economizer
    # The only motor current of a machine whose only mapped fan is the supply fan.
    if not (bindings.get("RF_PROOF") or bindings.get("RF_CMD")):
        amps = _one(i for i in curated if (info.get(i[0]) or {}).get("unit") == "A")
        if amps:
            entities["amps"] = amps
    found = _found(bindings, info)
    if "minOa" in found:
        entities["minOa"] = found["minOa"]
    if dual:
        if "hot" in found:  # the mapped heating valve is the preheat coil's
            entities.update(pre=entities["heat"], heat=found["hot"])
            if "heat" in card["modes"]:
                card["modes"]["pre"] = card["modes"].pop("heat")
        entities.update({k: found[k] for k in ("pre", "hotTemp") if k in found})
    shown = set(entities.values())
    heating = bool(bindings.get("HTG_VALVE_CMD"))
    return {
        "type": AHU,
        **card,
        "layout": "dual_deck" if dual else "single",
        # Before the mixing box only when a temperature after the preheat coil is mapped.
        "heating": None if not heating else "preheat" if bindings.get("PREHEAT_TEMP") else "main",
        "cooling": bool(bindings.get("CLG_VALVE_CMD")),
        "extra": [e for e in card["extra"] if e["entity"] not in shown],
    }


def hx_card(record, template, bindings, model, sections, info, sensors):
    """Configuration of the isometric card for one heat exchanger: its pumps, its valves."""
    card = _base(
        record, template, bindings, model, sections, sensors, HX_POINTS, HX_OUTPUTS, HX_SAFETIES
    )
    found = _found(bindings, info)
    if "valve1" in found and "valve2" in found:
        card["entities"].update(valve1=found["valve1"], valve2=found["valve2"])
        # The drawing shows each valve, so their common signal is listed under it.
        for tag, label in (("VALVE_CMD", "Valve command"), ("VALVE_FB", "Valve feedback")):
            if bindings.get(tag) and bindings[tag] not in found.values():
                card["extra"].append({"entity": bindings[tag], "label": label})
    if bindings.get("LEAD"):  # not every lead value tells which pump it is
        card["extra"].append({"entity": bindings["LEAD"], "label": "Lead pump"})
    valve = bindings.get("VALVE_CMD") or bindings.get("VALVE_FB")
    if template["id"] == "hx_steam" or any(
        _says(e, info, r"\bsteam\b") for e in (valve, found.get("valve1"))
    ):
        medium = "steam"
    else:
        medium = "water" if template["id"] == "hx_water" else "primary"
    return {"type": HX, **card, "medium": medium}


# Families that have an isometric drawing; every other machine keeps its P&ID alone.
FAMILIES = {"air_handling_unit": ahu_card, "heat_exchanger": hx_card}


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
