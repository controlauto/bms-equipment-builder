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
FROZEN_S = 12 * 3600  # a temperature that never changes for 12 hours is suspicious
SHORT_CYCLE_WINDOW_S = 3600
SHORT_CYCLE_STARTS = 6
OSCILLATION_WINDOW_S = 1800
OSCILLATION_REVERSALS = 6
OSCILLATION_SWING = 5.0  # percentage points between turning points
# Run status used to count starts: proof preferred, command as a fallback.
# Engineer-adjustable thresholds (integration options). Option key: (default, min, max, factor),
# where factor converts the option's unit (minutes, hours, °F, %) into the internal value.
OPTIONS = {
    "stale_minutes": (60, 1, 1440, 60, "stale_s"),
    "frozen_hours": (12, 1, 168, 3600, "frozen_s"),
    "settle_minutes": (2, 1, 60, 60, "settle_s"),
    "warmup_minutes": (20, 1, 240, 60, "warmup_s"),
    "short_cycle_starts": (6, 2, 60, 1, "short_cycle_starts"),
    "oscillation_reversals": (6, 2, 60, 1, "oscillation_reversals"),
    "oscillation_window_minutes": (30, 5, 240, 60, "oscillation_window_s"),
    "oscillation_swing_pct": (5, 1, 50, 1, "oscillation_swing"),
    "hx_capacity_band_f": (10, 1, 100, 1, "hx_capacity_band"),
    "hx_overheat_band_f": (15, 1, 100, 1, "hx_overheat_band"),
}


def resolve_limits(options=None):
    """Internal thresholds from integration options; invalid or missing values use defaults."""
    options = options or {}
    limits = {"short_cycle_window_s": SHORT_CYCLE_WINDOW_S}
    for key, (default, low, high, factor, name) in OPTIONS.items():
        value = options.get(key, default)
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = default
        if not low <= value <= high:
            value = default
        limits[name] = value * factor
    return limits


def _limits(limits):
    return limits or resolve_limits()


def _duration(seconds):
    """Short human duration for finding texts: 90 s, 2 min, 1 h 30 min, 12 h."""
    seconds = int(seconds)
    if seconds < 120:
        return f"{seconds} s"
    hours, minutes = divmod(seconds // 60, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


RUN_SIGNALS = (
    ("PUMP_A_PROOF", "PUMP_A_CMD", "Pump A"),
    ("PUMP_B_PROOF", "PUMP_B_CMD", "Pump B"),
    ("SF_PROOF", "SF_CMD", "Supply fan"),
    ("RF_PROOF", "RF_CMD", "Return fan"),
    ("P1_PROOF", "P1_CMD", "Pump 1"),
    ("P2_PROOF", "P2_CMD", "Pump 2"),
    ("P3_PROOF", "P3_CMD", "Pump 3"),
    ("FAN_PROOF", "FAN_CMD", "Tower fan"),
    ("RUN_PROOF", "RUN_CMD", "Drive"),
    ("CHILLER_RUN", "CHILLER_ENABLE", "Chiller"),
    ("BOILER_PROOF", "BOILER_ENABLE", "Boiler"),
)
MODULATING = ("VALVE_CMD", "VALVE_FB", "HTG_VALVE_CMD", "CLG_VALVE_CMD", "SPEED_CMD", "OA_DAMPER")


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
    na = record.get("not_applicable") or {}
    every = [p["tag"] for p in template["points"] if p["role"] == "safety_feedback"]
    safety = [t for t in every if t not in na]
    mapped = [t for t in safety if record["bindings"].get(t, {}).get("entity_id")]
    return {
        "total": len(safety),
        "mapped": len(mapped),
        "missing": [t for t in safety if t not in mapped],
        "not_applicable": [t for t in every if t in na],
    }


def analyze(record, template, states, limits=None):
    """Findings for one equipment record, most severe first."""
    if record.get("archived"):
        return []
    lim = _limits(limits)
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

    # Temperatures that have not changed for hours: stuck sensor or frozen communication.
    for tag, meta in pts.meta.items():
        value = pts.num(tag)
        if (
            value is None
            or meta["engineering_unit"] != "°F"
            or meta["role"] != "feedback"
            or not PLAUSIBLE["°F"][0] <= value <= PLAUSIBLE["°F"][1]
        ):
            continue
        if pts.steady(tag) >= lim["frozen_s"]:
            hours = int(pts.steady(tag) // 3600)
            found.append(
                _finding(
                    "sensor_frozen",
                    "info",
                    f"{meta['label']} unchanged for {hours} h",
                    f"Still {value:g} °F. Check the sensor, its controller and communication.",
                    [tag],
                )
            )

    # Command / proof disagreement that has persisted.
    for cmd, proof, name in COMMAND_PROOF:
        c, p = pts.flag(cmd), pts.flag(proof)
        if c is None or p is None or c == p:
            continue
        if min(pts.steady(cmd), pts.steady(proof)) < lim["settle_s"]:
            continue
        if c:
            found.append(
                _finding(
                    "command_without_proof",
                    "warning",
                    f"{name} commanded on without run proof",
                    f"Command has been on for over {_duration(lim['settle_s'])} with no proof. "
                    "Check motor, starter, overloads and the proof device.",
                    [cmd, proof],
                )
            )
        else:
            found.append(
                _finding(
                    "proof_without_command",
                    "warning",
                    f"{name} running without a command",
                    f"Proof has been on for over {_duration(lim['settle_s'])} while the command is "
                    "off. Check for hand/bypass mode or a stuck proof device.",
                    [cmd, proof],
                )
            )

    # Run proof versus motor current.
    for proof, amps_tag, name in PROOF_AMPS:
        p, amps = pts.flag(proof), pts.num(amps_tag)
        if p is None or amps is None or pts.steady(proof) < lim["settle_s"]:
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

    found += _heat_exchanger_rules(pts, lim)
    found += _air_handler_rules(pts)
    found.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["rule"]))
    return found


def _flow_proven(pts, minimum_s):
    """A pump has been proven on for at least minimum_s seconds."""
    for proof in ("PUMP_A_PROOF", "PUMP_B_PROOF"):
        if pts.flag(proof) is True and pts.steady(proof) >= minimum_s:
            return True
    return False


def _heat_exchanger_rules(pts, lim):
    if "SWT" not in pts.meta:
        return []
    found = []
    swt, rwt, sp, valve = pts.num("SWT"), pts.num("RWT"), pts.num("WATER_SP"), pts.num("VALVE_CMD")
    plausible = PLAUSIBLE["°F"]
    if swt is not None and not plausible[0] <= swt <= plausible[1]:
        return []  # sensor fault already reported; process rules would be noise
    if _flow_proven(pts, lim["warmup_s"]):
        if (
            valve is not None
            and sp is not None
            and valve >= 95
            and swt is not None
            and swt < sp - lim["hx_capacity_band"]
        ):
            found.append(
                _finding(
                    "hx_capacity",
                    "warning",
                    "Not reaching setpoint with the valve fully open",
                    f"Supply {swt:g} °F vs setpoint {sp:g} °F at {valve:g} % valve after more "
                    f"than {_duration(lim['warmup_s'])} of flow. Check steam/heating supply, "
                    "traps, strainer and valve stroke.",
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
    if (
        _flow_proven(pts, lim["settle_s"])
        and valve is not None
        and sp is not None
        and swt is not None
    ):
        if swt > sp + lim["hx_overheat_band"] and valve > 10:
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
    mat, rat = pts.num("MAT"), pts.num("RAT")
    # Downstream of a preheat coil the mixing box receives preheated outdoor air.
    source = "PREHEAT_TEMP" if pts.num("PREHEAT_TEMP") is not None else "OAT"
    oat, stream = pts.num(source), "OA" if source == "OAT" else "preheated OA"
    if None not in (mat, oat, rat):
        low, high = min(oat, rat) - 5, max(oat, rat) + 5
        if not low <= mat <= high:
            found.append(
                _finding(
                    "ahu_mixed_air_range",
                    "warning",
                    "Mixed air outside the outdoor/return range",
                    f"MAT {mat:g} °F is outside {oat:g} °F ({stream}) … {rat:g} °F (RA) "
                    "±5 °F with the fan running. Check sensor location (stratification) and "
                    "calibration.",
                    ["MAT", source, "RAT"],
                )
            )
    return found


def summarize(findings, coverage):
    counts = {"critical": 0, "warning": 0, "info": 0}
    for f in findings:
        counts[f["severity"]] += 1
    return {"counts": counts, "findings": findings, "safety": coverage}


def _binary(value):
    if value in (ON, "true", "1", "1.0", "running", "open"):
        return True
    if value in (OFF, "false", "0", "0.0", "stopped", "closed"):
        return False
    return None


def history_tags(record, template, limits=None):
    """Bound tags whose recent history the history rules need: {tag: window_seconds}."""
    lim = _limits(limits)
    meta = {p["tag"] for p in template["points"]}
    bound = {t for t, b in record["bindings"].items() if b.get("entity_id") and t in meta}
    wanted = {}
    for proof, cmd, _name in RUN_SIGNALS:
        tag = proof if proof in bound else cmd if cmd in bound else None
        if tag:
            wanted[tag] = lim["short_cycle_window_s"]
    for tag in MODULATING:
        if tag in bound:
            wanted[tag] = lim["oscillation_window_s"]
    return wanted


def count_starts(series, now, window=SHORT_CYCLE_WINDOW_S):
    """Off-to-on transitions within the window. series: [(timestamp, state)] oldest first."""
    starts, previous = 0, None
    for ts, state in series:
        value = _binary(state)
        if value is None:
            continue
        if previous is False and value is True and ts >= now - window:
            starts += 1
        previous = value
    return starts


def count_reversals(series, now, window=OSCILLATION_WINDOW_S, swing=OSCILLATION_SWING):
    """Direction changes between turning points at least `swing` apart within the window."""
    values = []
    for ts, state in series:
        if ts < now - window:
            continue
        try:
            values.append(float(state))
        except (TypeError, ValueError):
            continue
    reversals, direction, extreme = 0, 0, None
    for value in values:
        if extreme is None:
            extreme = value
            continue
        delta = value - extreme
        if direction >= 0 and delta <= -swing:
            reversals += direction > 0
            direction, extreme = -1, value
        elif direction <= 0 and delta >= swing:
            reversals += direction < 0
            direction, extreme = 1, value
        elif (direction > 0 and value > extreme) or (direction < 0 and value < extreme):
            extreme = value
    return reversals


def analyze_history(record, template, series, now, limits=None):
    """Findings that need recorder history. series: {tag: [(timestamp, state)]} oldest first."""
    if record.get("archived"):
        return []
    lim = _limits(limits)
    labels = {p["tag"]: p["label"] for p in template["points"]}
    found = []
    for proof, cmd, name in RUN_SIGNALS:
        tag = proof if proof in series else cmd if cmd in series else None
        if not tag:
            continue
        starts = count_starts(series[tag], now, lim["short_cycle_window_s"])
        if starts >= lim["short_cycle_starts"]:
            found.append(
                _finding(
                    "short_cycling",
                    "warning",
                    f"{name} short cycling",
                    f"{starts} starts in the last hour. Check demand deadbands, minimum run/off "
                    "times and proof stability.",
                    [tag],
                )
            )
    for tag in MODULATING:
        if tag not in series:
            continue
        reversals = count_reversals(
            series[tag], now, lim["oscillation_window_s"], lim["oscillation_swing"]
        )
        if reversals >= lim["oscillation_reversals"]:
            found.append(
                _finding(
                    "loop_oscillation",
                    "warning",
                    f"{labels.get(tag, tag)} oscillating",
                    f"{reversals} reversals of at least {lim['oscillation_swing']:g} % in the last "
                    f"{_duration(lim['oscillation_window_s'])}. Review loop tuning, valve sizing "
                    "and sensor placement.",
                    [tag],
                )
            )
    return found
