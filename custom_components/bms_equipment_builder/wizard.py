"""Conservative point suggestions and read-only engineering plans."""

from __future__ import annotations

import re

from .model import clean_record, template_by_id

ALIASES = {
    "SAT": ("sat", "supply air temperature", "supply air temp"),
    "RAT": ("rat", "return air temperature", "return air temp"),
    "MAT": ("mat", "mixed air temperature", "mixed air temp"),
    "OAT": ("oat", "outdoor air temperature", "outdoor air temp"),
    "SWT": ("swt", "supply water temperature", "supply temperature", "supply temp"),
    "RWT": ("rwt", "return water temperature", "return temperature", "return temp"),
    "WATER_SP": ("supply setpoint", "supply sp", "water setpoint"),
    "SF_PROOF": ("supply fan proof", "sf proof"),
    "SF_CMD": ("supply fan command", "sf command"),
    "RF_PROOF": ("return fan proof", "rf proof"),
    "RF_CMD": ("return fan command", "rf command"),
    "FILTER_DP": ("filter dp", "filters dp", "filter differential pressure"),
    "WATER_DP": ("water dp", "differential pressure"),
    "PUMP_A_PROOF": ("pump 1 proof", "pump 1 running", "pump 1 feedback"),
    "PUMP_B_PROOF": ("pump 2 proof", "pump 2 running", "pump 2 feedback"),
    "PUMP_A_CMD": ("pump 1 command", "pump 1 cmd"),
    "PUMP_B_CMD": ("pump 2 command", "pump 2 cmd"),
    "PUMP_A_AMPS": ("pump 1 current", "pump 1 amps"),
    "PUMP_B_AMPS": ("pump 2 current", "pump 2 amps"),
    "VALVE_CMD": ("valve command", "valve cmd"),
    "VALVE_FB": ("valve feedback", "valve position feedback"),
}


def words(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def unit(value):
    return str(value or "").strip().lower().replace("₂", "2").replace(" ", "")


def suggestions(record, catalog, entities, reserved):
    record = clean_record(record, catalog)
    t = template_by_id(catalog, record["template_id"])
    # Explicit scope: the equipment identifier must be present as a complete
    # token (or consecutive tokens) in the entity ID, never just a similar name.
    scope = words(record["id"]).replace(" ", "")
    used = {v["entity_id"] for v in record["bindings"].values() if v["entity_id"]}
    results = []
    for p in t["points"]:
        tag = p["tag"]
        if record["bindings"].get(tag, {}).get("entity_id"):
            continue
        candidates = []
        aliases = {words(tag), words(p["label"]), *map(words, ALIASES.get(tag, ()))}
        for e in entities:
            eid = e["entity_id"]
            if (
                eid in reserved
                or eid in used
                or not re.match(
                    r"^(sensor|binary_sensor|number|switch|input_number|input_boolean|select)\.",
                    eid,
                )
            ):
                continue
            domain, name = eid.split(".", 1)
            toks = words(name).split()
            if not any(
                "".join(toks[i:j]) == scope
                for i in range(min(len(toks), 12))
                for j in range(i + 1, min(len(toks), i + 4) + 1)
            ):
                continue
            if p["data_type"] == "binary" and domain not in (
                "binary_sensor",
                "switch",
                "input_boolean",
            ):
                continue
            if p["data_type"] == "analog" and domain not in ("sensor", "number", "input_number"):
                continue
            if p["engineering_unit"] and unit(p["engineering_unit"]) != unit(e.get("unit")):
                continue
            normalized = " " + words(name) + " "
            if p["role"] not in ("command", "setpoint") and re.search(
                r"\b(setpoint|sp|cmd|command|override|raw|manual|limit|threshold|kp|ki)\b",
                normalized,
            ):
                continue
            matches = [a for a in aliases if a and " " + a + " " in normalized]
            if not matches:
                continue
            candidates.append(
                {
                    "entity_id": eid,
                    "label": e.get("label", eid),
                    "unit": e.get("unit"),
                    "score": max(len(a.split()) for a in matches),
                }
            )
        candidates.sort(key=lambda x: (-x["score"], x["entity_id"]))
        if candidates:
            results.append(
                {
                    "tag": tag,
                    "label": p["label"],
                    "candidates": candidates[:5],
                    "unique": len(candidates) == 1,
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
