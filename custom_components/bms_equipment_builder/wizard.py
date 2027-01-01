"""Conservative point suggestions and read-only engineering plans."""

from __future__ import annotations

import re

from .model import SHARED_TAGS, clean_record, template_by_id

ALIASES = {
    # Names an APC network card gives its BACnet objects.
    "INPUT_V": ("utility voltage 1",),
    "INPUT_HZ": ("utility input frequency",),
    "OUTPUT_V": ("output voltage 1",),
    "OUTPUT_A": ("output load current 1",),
    "LOAD_W_PCT": ("output watts phase 1",),
    "LOAD_VA_PCT": ("output va phase 1",),
    "BATT_CHARGE": ("battery state of charge",),
    "BATT_V": ("positive battery voltage",),
    "COMM_LOSS": ("lostupscomm",),
    "ON_BATTERY": ("onbattery",),
    "LOW_BATTERY": ("lowbattery",),
    "BATT_REPLACE": ("badbattery",),
    "BATT_DISCONNECTED": ("batterydisconnected",),
    "CHARGER_FAULT": ("batterychargerinoperable",),
    "SELF_TEST_FAILED": ("selftestfailed",),
    "SAT": ("sat", "supply air temperature", "supply air temp", "discharge air temperature"),
    "RAT": ("rat", "return air temperature", "return air temp"),
    "MAT": ("mat", "mixed air temperature", "mixed air temp"),
    "PREHEAT_TEMP": (
        "preheat leaving air temperature",
        "preheat temperature",
        "post preheat temperature",
        "after preheat temperature",
    ),
    "OAT": (
        "oat",
        "outdoor air temperature",
        "outdoor air temp",
        "outside air temperature",
        "outside air temp",
    ),
    "SWT": (
        "swt",
        "supply water temperature",
        "supply water temp",
        "supply temperature",
        "supply temp",
        "hot water supply",
    ),
    "RWT": (
        "rwt",
        "return water temperature",
        "return water temp",
        "return temperature",
        "return temp",
        "hot water return",
    ),
    "WATER_SP": (
        "supply setpoint",
        "supply sp",
        "water setpoint",
        "supply water setpoint",
        "effective supply setpoint",
        "calculated supply setpoint",
        "calc supply sp",
    ),
    "SF_PROOF": ("supply fan proof", "sf proof", "fan proof", "supply fan status"),
    "SF_CMD": ("supply fan command", "sf command", "supply fan", "supply fan run"),
    "RF_PROOF": ("return fan proof", "rf proof", "return fan status"),
    "RF_CMD": ("return fan command", "rf command", "return fan"),
    "OA_DAMPER": ("outdoor air damper", "oa damper", "oad", "outside air damper"),
    "RA_DAMPER": ("return air damper", "ra damper", "return damper"),
    "EA_DAMPER": (
        "exhaust air damper",
        "ea damper",
        "spill damper",
        "spill air damper",
        "relief damper",
        "exhaust damper",
    ),
    "SAT_SP": ("supply air setpoint", "sat setpoint", "sat sp", "discharge air setpoint"),
    "MIN_OA_SP": ("minimum outdoor air", "min oa", "minimum oa position", "min outside air"),
    "HTG_VALVE_CMD": ("heating valve", "heating command", "hot deck"),
    "CLG_VALVE_CMD": ("cooling valve", "cooling command", "cold deck"),
    "FILTER_DP": ("filter dp", "filters dp", "filter differential pressure", "dp filters"),
    "FREEZE_TRIP": ("freeze", "freezestat", "freeze stat", "low limit"),
    "STATIC_LIMIT": ("high static", "static limit", "static safety"),
    "WATER_DP": ("water dp", "differential pressure", "diff pressure"),
    "PUMP_A_PROOF": ("pump 1 proof", "pump 1 running", "pump 1 feedback", "pump 1 status"),
    "PUMP_B_PROOF": ("pump 2 proof", "pump 2 running", "pump 2 feedback", "pump 2 status"),
    "PUMP_A_CMD": ("pump 1 command", "pump 1 cmd"),
    "PUMP_B_CMD": ("pump 2 command", "pump 2 cmd"),
    "PUMP_A_AMPS": ("pump 1 current", "pump 1 amps"),
    "PUMP_B_AMPS": ("pump 2 current", "pump 2 amps"),
    "VALVE_CMD": (
        "valve command",
        "valve cmd",
        "heating valve command",
        "steam valve",
        "valve output",
        "valve open",
    ),
    "VALVE_FB": ("valve feedback", "valve position feedback", "valve position"),
    "HIGH_TEMP_TRIP": ("high temp", "high temperature", "overtemp", "high limit"),
    "LEAD": ("lead pump", "lead select", "lead"),
    "STEAM_PRESSURE": ("steam pressure", "header pressure"),
    "DA_LEVEL": ("water level", "da level", "tank level"),
    "DA_PRESSURE": ("da pressure", "tank pressure"),
    "DA_TEMP": ("da temperature", "tank temperature"),
}
NON_FEEDBACK = re.compile(
    r"\b(setpoint|sp|cmd|command|override|raw|manual|limit|threshold|kp|ki|kd|gain|"
    r"minimum|maximum|min|max|deadband|span|fallback)\b"
)
# Writable settings are never the live command itself.
SETTING = re.compile(
    r"\b(manual|maximum|minimum|max|min|limit|fallback|deadband|span|gain|kp|ki|kd|threshold)\b"
)
# HA-side alarm aggregators derive from sensors; they are not independent safety devices.
SOFTWARE_ALARM = re.compile(r"\b(alarm panel|industrial alarm)\b")
DOMAINS = re.compile(r"^(sensor|binary_sensor|number|switch|input_number|input_boolean|select)\.")


def words(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def unit(value):
    return str(value or "").strip().lower().replace("₂", "2").replace(" ", "")


def equipment_scopes(record):
    """Compact identifiers an entity must contain: ID, name and controller reference.

    "HX-74" -> "hx74", "DA Tank" -> "datank", controller reference "CV76" -> "cv76".
    """
    sources = (record["id"], record["name"], record.get("controller", {}).get("reference", ""))
    scopes = {words(v).replace(" ", "") for v in sources}
    return {s for s in scopes if len(s) >= 3}


def _in_scope(tokens, scopes):
    for i in range(min(len(tokens), 12)):
        for j in range(i + 1, min(len(tokens), i + 4) + 1):
            joined = "".join(tokens[i:j])
            for scope in scopes:
                if joined == scope:
                    return True
                # "hx75t" belongs to "hx75": letters after the final digit are a variant suffix,
                # but "hx751" is a different unit.
                if (
                    scope[-1].isdigit()
                    and joined.startswith(scope)
                    and joined[len(scope) :].isalpha()
                    and len(joined) - len(scope) <= 2
                ):
                    return True
    return False


def suggestions(record, catalog, entities, reserved):
    """Candidate entities for unbound points, scored by evidence. Never applied automatically."""
    record = clean_record(record, catalog)
    t = template_by_id(catalog, record["template_id"])
    scopes = equipment_scopes(record)
    used = {v["entity_id"] for v in record["bindings"].values() if v["entity_id"]}
    # Entities the engineer already listed for monitoring this equipment are in scope too.
    monitored = {m["entity_id"] for m in record.get("monitor_entities", [])}
    pool = []
    for e in entities:
        eid = e["entity_id"]
        if eid in used or not DOMAINS.match(eid):
            continue
        domain, name = eid.split(".", 1)
        id_words, label_words = words(name), words(e.get("label") or "")
        by_id = _in_scope(id_words.split(), scopes)
        by_label = _in_scope(label_words.split(), scopes)
        listed = eid in monitored
        if by_id or by_label or listed:
            pool.append(
                {
                    "entity": e,
                    "domain": domain,
                    "id_text": f" {id_words} ",
                    "label_text": f" {label_words} ",
                    "both": by_id and by_label,
                    "listed": listed,
                    "reserved": eid in reserved,
                }
            )
    results = []
    for p in t["points"]:
        tag = p["tag"]
        if record["bindings"].get(tag, {}).get("entity_id"):
            continue
        aliases = {words(tag), words(p["label"]), *map(words, ALIASES.get(tag, ()))}
        aliases.discard("")
        candidates = []
        for item in pool:
            e, domain = item["entity"], item["domain"]
            id_text, label_text, both = item["id_text"], item["label_text"], item["both"]
            # Bound by another equipment: only a shared building point (OAT) may be reused.
            if item["reserved"] and tag not in SHARED_TAGS:
                continue
            if p["data_type"] == "binary" and domain not in (
                "binary_sensor",
                "switch",
                "input_boolean",
            ):
                continue
            if p["data_type"] == "analog" and domain not in ("sensor", "number", "input_number"):
                continue
            # A measured value comes from a sensor; number entities are writable settings.
            if p["role"] == "feedback" and p["data_type"] == "analog" and domain != "sensor":
                continue
            if p["engineering_unit"] and unit(p["engineering_unit"]) != unit(e.get("unit")):
                continue
            text = id_text + label_text
            if p["role"] not in ("command", "setpoint") and NON_FEEDBACK.search(text):
                continue
            if p["role"] == "setpoint" and not re.search(r"\b(setpoint|sp)\b", text):
                continue
            if p["role"] == "command" and SETTING.search(text):
                continue
            if p["role"] == "safety_feedback" and SOFTWARE_ALARM.search(text):
                continue
            matches = [a for a in aliases if f" {a} " in id_text or f" {a} " in label_text]
            if not matches:
                continue
            evidence = max(len(a.split()) for a in matches)
            reasons = ["name: " + max(matches, key=len)]
            if p["engineering_unit"]:
                reasons.append("unit " + p["engineering_unit"])
            if both:
                evidence += 1
                reasons.append("equipment in ID and name")
            if item["listed"]:
                evidence += 1
                reasons.append("listed in this equipment's monitoring")
            if item["reserved"]:
                reasons.append("shared with other equipment")
            needs_review = p["role"] == "safety_feedback" and " alarm " in text
            if needs_review:
                reasons.append("alarm signal: confirm it is the independent safety device")
            candidates.append(
                {
                    "entity_id": e["entity_id"],
                    "label": e.get("label", e["entity_id"]),
                    "unit": e.get("unit"),
                    "score": evidence,
                    "reasons": reasons,
                    "needs_review": needs_review,
                }
            )
        candidates.sort(key=lambda x: (-x["score"], x["entity_id"]))
        if candidates:
            top = candidates[0]["score"]
            results.append(
                {
                    "tag": tag,
                    "label": p["label"],
                    "role": p["role"],
                    "candidates": candidates[:5],
                    # Unique: one candidate, or one that clearly outranks the rest.
                    "unique": not candidates[0]["needs_review"]
                    and (
                        len(candidates) == 1
                        or (len(candidates) > 1 and top - candidates[1]["score"] >= 2)
                    ),
                }
            )
    # Never suggest the same source as a unique match for two points.
    counts = {}
    for row in results:
        if row["unique"]:
            eid = row["candidates"][0]["entity_id"]
            counts[eid] = counts.get(eid, 0) + 1
    for row in results:
        if row["unique"] and counts[row["candidates"][0]["entity_id"]] > 1:
            row["unique"] = False
    return results


def dashboard_config(record, template):
    """Native Lovelace config: only markdown and history, never controls."""
    rows = ["| Point | Live value |", "|---|---|"]
    trend = []
    for p in template["points"]:
        eid = record["bindings"].get(p["tag"], {}).get("entity_id")
        value = (
            "{{ states('"
            + eid
            + "') }} {{ state_attr('"
            + eid
            + "', 'unit_of_measurement') or '' }}"
            if eid
            else "Unbound"
        )
        rows.append("| " + p["label"] + " | " + value + " |")
        if eid and p["tag"] in record.get("trend_points", []) and eid not in trend:
            trend.append(eid)
    cards = [
        {"type": "markdown", "content": "## Equipment monitoring · read only\n" + "\n".join(rows)},
        {
            "type": "markdown",
            "content": "## Engineering sequence (reference only)\n" + template["sequence"],
        },
    ]
    if record.get("alarm_reviews"):
        review = ["| Point | Reviewed low | Reviewed high |", "|---|---|---|"]
        for tag, rule in record["alarm_reviews"].items():
            review.append(
                f"| {tag} | "
                f"{rule['low'] if rule['low'] is not None else '—'} | "
                f"{rule['high'] if rule['high'] is not None else '—'} |"
            )
        cards.append(
            {
                "type": "markdown",
                "content": "## Alarm engineering review (inactive)\n" + "\n".join(review),
            }
        )
    for i in range(0, len(trend), 6):
        cards.append(
            {
                "type": "history-graph",
                "title": "Reviewed trends · Recorder history",
                "hours_to_show": 24,
                "entities": trend[i : i + 6],
            }
        )
    return {
        "views": [
            {
                "title": "Equipment overview",
                "path": "overview",
                "icon": "mdi:factory",
                "cards": cards,
            }
        ]
    }


def template_sheet(catalog, record, inputs, sheet_id):
    """Compose isolated synthetic test circuits for every compatible template block."""
    from .model import simulation_sheet

    record = clean_record(record, catalog)
    t = template_by_id(catalog, record["template_id"])
    if not isinstance(inputs, dict) or set(inputs) - set(t["logic"]):
        raise ValueError("Provide explicit synthetic inputs for every template block")
    blocks, wires = [], []
    skipped = []
    offset = 0
    for i, kind in enumerate(t["logic"]):
        block = catalog["blocks"][kind]
        if any(
            p["type"] not in ("number", "boolean") for p in block["inputs"] + block["outputs"]
        ) or any(p.get("kind") == "number" and p.get("default") is None for p in block["params"]):
            skipped.append(kind)
            continue
        if kind not in inputs:
            raise ValueError(
                "Provide explicit synthetic inputs for every compatible template block"
            )
        part = simulation_sheet(catalog, kind, inputs[kind], {}, sheet_id)
        prefix = f"b{i}_"
        height = max((b["position"]["y"] for b in part["blocks"]), default=0) + 160
        for b in part["blocks"]:
            blocks.append(
                {
                    **b,
                    "id": prefix + b["id"],
                    "position": {"x": b["position"]["x"], "y": b["position"]["y"] + offset},
                }
            )
        for w in part["wires"]:
            wires.append(
                {
                    **w,
                    "id": prefix + w["id"],
                    "from": {**w["from"], "block": prefix + w["from"]["block"]},
                    "to": {**w["to"], "block": prefix + w["to"]["block"]},
                }
            )
        offset += height
    return {
        "schema": "bas-wiresheet/1",
        "id": sheet_id,
        "name": "SIMULATION ONLY — " + record["name"] + " template test bench",
        "mode": "monitoring",
        "blocks": blocks,
        "wires": wires,
        "skipped": skipped,
    }


# Blocks a monitoring sheet may contain: they read, check and show; none of them can write.
MONITORING_BLOCKS = frozenset({"entity_input", "data_freshness", "status_display", "alarm"})


def monitoring_sheet(catalog, record, limits=None):
    """BAS Wire Sheet monitoring draft for one equipment: one row per bound point.

    Every bound analog or binary point becomes Entity Input -> Status Display. Analog readings
    also get a Data Freshness check with the Builder's stale threshold, and independent safety
    statuses get a critical Alarm. Monitoring only: no block in the sheet can write or command.
    """
    from .insights import PLAUSIBLE, resolve_limits

    limits = limits or resolve_limits()
    # Saved inventory records are already validated; only their identity and bindings are read.
    if not isinstance(record, dict) or not isinstance(record.get("bindings"), dict):
        raise ValueError("Invalid equipment record")
    template = template_by_id(catalog, record["template_id"])
    blocks, wires, skipped = [], [], []
    row = 0

    def wire(source, port, target, target_port):
        wires.append(
            {
                "id": f"w{len(wires) + 1}",
                "from": {"block": source, "port": port},
                "to": {"block": target, "port": target_port},
            }
        )

    for point in template["points"]:
        tag = point["tag"]
        entity = record["bindings"].get(tag, {}).get("entity_id")
        if not entity:
            continue
        if point["data_type"] not in ("analog", "binary"):
            skipped.append(tag)
            continue
        y = 40 + 120 * row
        row += 1
        key = re.sub(r"[^a-z0-9]+", "_", tag.lower()).strip("_")
        analog = point["data_type"] == "analog"
        unit = point["engineering_unit"] or ""
        low, high = PLAUSIBLE.get(unit, (None, None)) if analog else (None, None)
        source = f"in_{key}"
        blocks.append(
            {
                "id": source,
                "type": "entity_input",
                "position": {"x": 40, "y": y},
                "params": {
                    "entity_id": entity,
                    "value_type": "number" if analog else "boolean",
                    "unit": unit,
                    "valid_min": low,
                    "valid_max": high,
                    "equipment": record["id"],
                    "sample_evidence": "changes_only",
                    "rest_values": [],
                },
            }
        )
        label = f"{record['name']} {point['label']}"[:80]
        blocks.append(
            {
                "id": f"show_{key}",
                "type": "status_display",
                "position": {"x": 655, "y": y},
                "params": {"label": label, "ha_publish": "Off", "ha_unit": ""},
            }
        )
        wire(source, "value", f"show_{key}", "in")
        if analog and point["role"] not in ("setpoint", "command"):
            stale = int(limits["stale_s"])
            blocks.append(
                {
                    "id": f"fresh_{key}",
                    "type": "data_freshness",
                    "position": {"x": 340, "y": y + 50},
                    "params": {
                        "stale_after_s": min(stale, 86400),
                        "justification": (
                            f"BMS Equipment Builder stale threshold ({stale // 60} min)"
                        ),
                    },
                }
            )
            blocks.append(
                {
                    "id": f"fresh_show_{key}",
                    "type": "status_display",
                    "position": {"x": 960, "y": y + 50},
                    "params": {
                        "label": f"{label} freshness"[:80],
                        "ha_publish": "Off",
                        "ha_unit": "",
                    },
                }
            )
            wire(source, "sample", f"fresh_{key}", "sample")
            wire(f"fresh_{key}", "status", f"fresh_show_{key}", "in")
        if point["role"] == "safety_feedback" and not analog:
            blocks.append(
                {
                    "id": f"alarm_{key}",
                    "type": "alarm",
                    "position": {"x": 340, "y": y + 50},
                    "params": {
                        "label": f"{record['name']}: {point['label']} active"[:80],
                        "severity": "critical",
                        "delay_s": 5,
                    },
                }
            )
            wire(source, "value", f"alarm_{key}", "in")
    if not blocks:
        raise ValueError("Bind at least one analog or binary point before building the sheet")
    if {b["type"] for b in blocks} - MONITORING_BLOCKS:
        raise ValueError("Monitoring sheets may only read, check and display")
    return {
        "schema": "bas-wiresheet/1",
        "id": "mon_" + record["id"],
        "name": f"MONITORING — {record['name']}",
        "mode": "monitoring",
        "blocks": blocks,
        "wires": wires,
        "skipped": skipped,
    }
