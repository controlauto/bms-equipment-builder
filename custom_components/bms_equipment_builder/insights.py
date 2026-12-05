"""Read-only fault detection and diagnostics (FDD) over live equipment points.

Every rule only reads Home Assistant states of points the engineer bound to the equipment.
Nothing here writes, commands or alarms: findings are review aids shown in the panel.

states: {entity_id: {"state": str, "unit": str | None, "age": s since last report,
                     "changed": s since last state change}}
"""

from __future__ import annotations

ON, OFF = "on", "off"
SETTLE_S = 120  # a command/proof disagreement must persist this long
WARMUP_S = 20 * 60  # heat exchangers get this long after pump start before capacity checks
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}

# Plausible ranges per engineering unit; values outside are sensor faults, not process values.
PLAUSIBLE = {
    "°F": (-30.0, 260.0),
    "%": (-1.0, 101.0),
    "psi": (-1.0, 300.0),
    "A": (-0.5, 500.0),
    "inH₂O": (-1.0, 15.0),
    "Hz": (-1.0, 75.0),
}

COMMAND_PROOF = (
    ("PUMP_A_CMD", "PUMP_A_PROOF", "Pump A"),
    ("PUMP_B_CMD", "PUMP_B_PROOF", "Pump B"),
    ("SF_CMD", "SF_PROOF", "Supply fan"),
    ("RF_CMD", "RF_PROOF", "Return fan"),
    ("P1_CMD", "P1_PROOF", "Pump 1"),
    ("P2_CMD", "P2_PROOF", "Pump 2"),
    ("P3_CMD", "P3_PROOF", "Pump 3"),
    ("FAN_CMD", "FAN_PROOF", "Tower fan"),
    ("RUN_CMD", "RUN_PROOF", "Drive"),
    ("CHILLER_ENABLE", "CHILLER_RUN", "Chiller"),
    ("BOILER_ENABLE", "BOILER_PROOF", "Boiler"),
)
PROOF_AMPS = (
    ("PUMP_A_PROOF", "PUMP_A_AMPS", "Pump A"),
    ("PUMP_B_PROOF", "PUMP_B_AMPS", "Pump B"),
    ("P1_PROOF", "P1_AMPS", "Pump 1"),
    ("P2_PROOF", "P2_AMPS", "Pump 2"),
    ("P3_PROOF", "P3_AMPS", "Pump 3"),
    ("RUN_PROOF", "CURRENT", "Drive"),
)
RUNNING_AMPS = 1.0
IDLE_AMPS = 0.5


class _Points:
    """Live view of one equipment's bound points by tag."""

    def __init__(self, record, template, states):
        self.meta = {p["tag"]: p for p in template["points"]}
        self.live = {}
        for tag, binding in record["bindings"].items():
            entity = binding.get("entity_id")
            if entity and entity in states and tag in self.meta:
                self.live[tag] = states[entity]

    def state(self, tag):
        live = self.live.get(tag)
        if live is None or live["state"] in ("unavailable", "unknown"):
            return None
        return live["state"]

    def num(self, tag):
        value = self.state(tag)
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def flag(self, tag):
        """True/False for a binary point (on/off, or 1/0 for numeric bindings); None if unknown."""
        value = self.state(tag)
        if value in (ON, "true", "1", "1.0", "running", "open"):
            return True
        if value in (OFF, "false", "0", "0.0", "stopped", "closed"):
            return False
        return None

    def steady(self, tag):
        """Seconds since this point last changed (0 when unknown)."""
        live = self.live.get(tag)
        return (live or {}).get("changed") or 0


def _finding(rule, severity, title, detail, points):
    return {"rule": rule, "severity": severity, "title": title, "detail": detail, "points": points}


def safety_coverage(record, template):
    safety = [p["tag"] for p in template["points"] if p["role"] == "safety_feedback"]
    mapped = [t for t in safety if record["bindings"].get(t, {}).get("entity_id")]
    return {
        "total": len(safety),
        "mapped": len(mapped),
        "missing": [t for t in safety if t not in mapped],
    }


def analyze(record, template, states):
    """Findings for one equipment record, most severe first."""
    if record.get("archived"):
        return []
    pts = _Points(record, template, states)
    found = []

    # Safety statuses that report a trip.
    for tag, meta in pts.meta.items():
        if meta["role"] == "safety_feedback" and pts.flag(tag) is True:
            found.append(
                _finding(
                    "safety_active",
                    "critical",
                    f"{meta['label']} is active",
                    "The bound safety status reports a trip. Check the equipment on site.",
                    [tag],
                )
            )

    # Physically impossible readings: wiring, open circuit or scaling.
    for tag, meta in pts.meta.items():
        value = pts.num(tag)
        bounds = PLAUSIBLE.get(meta["engineering_unit"] or "")
        if value is None or bounds is None or meta["data_type"] != "analog":
            continue
        low, high = bounds
        if not low <= value <= high:
            hint = (
                "typical of an open or unwired temperature sensor"
                if meta["engineering_unit"] == "°F" and value <= -39
                else "outside the physical range for this point"
            )
            found.append(
                _finding(
                    "sensor_implausible",
                    "warning",
                    f"{meta['label']} reads {value:g} {meta['engineering_unit']}",
                    f"Reading is {hint}. Check sensor, wiring and scaling.",
                    [tag],
                )
            )

    # Reviewed engineering limits entered by the engineer.
    for tag, rule in (record.get("alarm_reviews") or {}).items():
        value = pts.num(tag)
        if value is None or tag not in pts.meta:
            continue
        unit = pts.meta[tag]["engineering_unit"] or ""
        if rule.get("high") is not None and value > rule["high"]:
            found.append(
                _finding(
                    "reviewed_limit",
                    "warning",
                    f"{pts.meta[tag]['label']} above reviewed limit",
                    f"{value:g} {unit} > {rule['high']:g} {unit}.",
                    [tag],
                )
            )
        if rule.get("low") is not None and value < rule["low"]:
            found.append(
                _finding(
                    "reviewed_limit",
                    "warning",
                    f"{pts.meta[tag]['label']} below reviewed limit",
                    f"{value:g} {unit} < {rule['low']:g} {unit}.",
                    [tag],
                )
            )

    # Command / proof disagreement that has persisted.
    for cmd, proof, name in COMMAND_PROOF:
        c, p = pts.flag(cmd), pts.flag(proof)
        if c is None or p is None or c == p:
            continue
        if min(pts.steady(cmd), pts.steady(proof)) < SETTLE_S:
            continue
        if c:
            found.append(
                _finding(
                    "command_without_proof",
                    "warning",
                    f"{name} commanded on without run proof",
                    "Command has been on for over 2 minutes with no proof. Check motor, starter, "
                    "overloads and the proof device.",
                    [cmd, proof],
                )
            )
        else:
            found.append(
                _finding(
                    "proof_without_command",
                    "warning",
                    f"{name} running without a command",
                    "Proof has been on for over 2 minutes while the command is off. Check for "
                    "hand/bypass mode or a stuck proof device.",
                    [cmd, proof],
                )
            )

    # Run proof versus motor current.
    for proof, amps_tag, name in PROOF_AMPS:
        p, amps = pts.flag(proof), pts.num(amps_tag)
        if p is None or amps is None or pts.steady(proof) < SETTLE_S:
            continue
        if p and amps < IDLE_AMPS:
            found.append(
                _finding(
                    "proof_without_current",
                    "warning",
                    f"{name} proven on but drawing {amps:g} A",
                    "Run proof is on with no motor current. Check the proof source and the CT.",
                    [proof, amps_tag],
                )
            )
        elif not p and amps > RUNNING_AMPS:
            found.append(
                _finding(
                    "current_without_proof",
                    "warning",
                    f"{name} draws {amps:g} A without run proof",
                    "Motor current is present while proof is off. Check the proof device.",
                    [proof, amps_tag],
                )
            )

    found += _heat_exchanger_rules(pts)
    found += _air_handler_rules(pts)
    found.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["rule"]))
    return found


def _flow_proven(pts, minimum_s):
    """A pump has been proven on for at least minimum_s seconds."""
    for proof in ("PUMP_A_PROOF", "PUMP_B_PROOF"):
        if pts.flag(proof) is True and pts.steady(proof) >= minimum_s:
            return True
    return False


def _heat_exchanger_rules(pts):
    if "SWT" not in pts.meta:
        return []
    found = []
    swt, rwt, sp, valve = pts.num("SWT"), pts.num("RWT"), pts.num("WATER_SP"), pts.num("VALVE_CMD")
    plausible = PLAUSIBLE["°F"]
    if swt is not None and not plausible[0] <= swt <= plausible[1]:
        return []  # sensor fault already reported; process rules would be noise
    if _flow_proven(pts, WARMUP_S):
        if (
            valve is not None
            and sp is not None
            and valve >= 95
            and swt is not None
            and swt < sp - 10
        ):
            found.append(
                _finding(
                    "hx_capacity",
                    "warning",
                    "Not reaching setpoint with the valve fully open",
                    f"Supply {swt:g} °F vs setpoint {sp:g} °F at {valve:g} % valve after more "
                    "than 20 minutes of flow. Check steam/heating supply, traps, strainer and "
                    "valve stroke.",
                    ["SWT", "WATER_SP", "VALVE_CMD"],
                )
            )
        if swt is not None and rwt is not None and rwt > swt + 5:
            found.append(
                _finding(
                    "hx_reversed_delta_t",
                    "warning",
                    "Return water warmer than supply",
                    f"Return {rwt:g} °F vs supply {swt:g} °F with flow proven. Sensors may be "
                    "swapped or mislocated.",
                    ["SWT", "RWT"],
                )
            )
    if _flow_proven(pts, SETTLE_S) and valve is not None and sp is not None and swt is not None:
        if swt > sp + 15 and valve > 10:
            found.append(
                _finding(
                    "hx_overheat",
                    "warning",
                    "Supply well above setpoint with the valve open",
                    f"Supply {swt:g} °F vs setpoint {sp:g} °F at {valve:g} % valve. Check for a "
                    "leaking valve, wrong valve feedback or a control issue.",
                    ["SWT", "WATER_SP", "VALVE_CMD"],
                )
            )
    both = [p for p in ("PUMP_A_PROOF", "PUMP_B_PROOF") if pts.flag(p) is True]
    if "LEAD" in pts.meta and len(both) == 2 and min(pts.steady(p) for p in both) > 600:
        found.append(
            _finding(
                "both_pumps_running",
                "info",
                "Both pumps running",
                "Lead and lag pumps have both been proven on for over 10 minutes. Confirm this "
                "staging is intended.",
                both,
            )
        )
    return found


def _air_handler_rules(pts):
    if "MAT" not in pts.meta:
        return []
    found = []
    fan_tag = "SF_PROOF" if pts.flag("SF_PROOF") is not None else "SF_CMD"
    if pts.flag(fan_tag) is not True or pts.steady(fan_tag) < 600:
        return []  # mixed air is only meaningful after 10 minutes of airflow
    mat, oat, rat = pts.num("MAT"), pts.num("OAT"), pts.num("RAT")
    if None not in (mat, oat, rat):
        low, high = min(oat, rat) - 5, max(oat, rat) + 5
        if not low <= mat <= high:
            found.append(
                _finding(
                    "ahu_mixed_air_range",
                    "warning",
                    "Mixed air outside the outdoor/return range",
                    f"MAT {mat:g} °F is outside {oat:g} °F (OA) … {rat:g} °F (RA) ±5 °F with the "
                    "fan running. Check sensor location (stratification) and calibration.",
                    ["MAT", "OAT", "RAT"],
                )
            )
    return found


def summarize(findings, coverage):
    counts = {"critical": 0, "warning": 0, "info": 0}
    for f in findings:
        counts[f["severity"]] += 1
    return {"counts": counts, "findings": findings, "safety": coverage}
