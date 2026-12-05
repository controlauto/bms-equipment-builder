"""1.7.0: history rules, frozen sensors, recurring findings and the equipment report."""

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.coordinator import equipment_status
from custom_components.bms_equipment_builder.insights import (
    FROZEN_S,
    analyze,
    analyze_history,
    count_reversals,
    count_starts,
    history_tags,
)
from custom_components.bms_equipment_builder.model import clean_record, template_by_id
from custom_components.bms_equipment_builder.report import equipment_report

CATALOG = load_catalog()
HX = template_by_id(CATALOG, "hx_leadlag")
NOW = 1_800_000_000.0


def record(**tags):
    rec = {
        "id": "hx_9",
        "name": "HX-9",
        "template_id": "hx_leadlag",
        "bindings": {tag: {"entity_id": f"sensor.hx9_{tag.lower()}"} for tag in tags},
    }
    return clean_record(rec, CATALOG)


def series(*points):
    """(minutes ago, state) pairs -> [(timestamp, state)] oldest first."""
    return sorted((NOW - minutes * 60, state) for minutes, state in points)


def test_count_starts_only_counts_off_to_on_in_window():
    s = series((90, "off"), (80, "on"), (55, "off"), (50, "on"), (40, "off"), (30, "on"))
    assert count_starts(s, NOW) == 2  # the start 80 minutes ago is outside the hour
    assert count_starts(series((10, "unavailable"), (5, "on")), NOW) == 0


def test_count_reversals_ignores_small_noise():
    swings = series(*[(30 - i * 2, v) for i, v in enumerate([40, 60, 40, 60, 40, 60, 40, 60])])
    assert count_reversals(swings, NOW) == 6
    noise = series(*[(30 - i * 2, v) for i, v in enumerate([50, 52, 49, 53, 50, 52, 49, 51])])
    assert count_reversals(noise, NOW) == 0  # under the 5 % swing
    ramp = series(*[(30 - i * 2, v) for i, v in enumerate(range(0, 100, 10))])
    assert count_reversals(ramp, NOW) == 0


def test_history_rules():
    rec = record(PUMP_A_PROOF="on", VALVE_CMD=50, SWT=140)
    assert history_tags(rec, HX) == {"PUMP_A_PROOF": 3600, "VALVE_CMD": 1800}
    cycling = series(*[(55 - i * 8, "on" if i % 2 else "off") for i in range(14)])
    hunting = series(*[(29 - i * 2, 30 if i % 2 else 70) for i in range(14)])
    found = analyze_history(rec, HX, {"PUMP_A_PROOF": cycling, "VALVE_CMD": hunting}, NOW)
    assert [f["rule"] for f in found] == ["short_cycling", "loop_oscillation"]
    assert found[0]["title"] == "Pump A short cycling"
    steady = series((50, "off"), (45, "on"))
    assert analyze_history(rec, HX, {"PUMP_A_PROOF": steady}, NOW) == []


def test_frozen_temperature_is_info_and_setpoints_are_exempt():
    rec = record(SWT=140, WATER_SP=140)
    states = {
        "sensor.hx9_swt": {"state": "140", "unit": "°F", "age": 5, "changed": FROZEN_S + 3600},
        "sensor.hx9_water_sp": {"state": "140", "unit": "°F", "age": 5, "changed": FROZEN_S * 3},
    }
    found = analyze(rec, HX, states)
    assert [(f["rule"], f["severity"], f["points"]) for f in found] == [
        ("sensor_frozen", "info", ["SWT"])
    ]


def test_report_escapes_and_summarises():
    rec = record(SWT=140)
    rec["name"] = "<script>alert(1)</script>"
    rec["checks"] = {"T1": {"result": "pass", "evidence": "SWT=140 °F & proof <on>"}}
    rec["revision"] = 3
    states = {"sensor.hx9_swt": {"state": "140", "unit": "°F", "age": 1, "changed": 1}}
    ctx = {"entities": set(states), "states": states, "shared": {}}
    status = equipment_status(rec, HX, ctx)
    html = equipment_report(
        rec, HX, status, states, [{"time": "t", "action": "created", "user": "<b>x</b>"}], "now"
    )
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html and "&lt;b&gt;x&lt;/b&gt;" in html
    assert "proof &lt;on&gt;" in html
    assert "sensor.hx9_swt" in html and "1 / 15" in html
    assert "HIGH_TEMP_TRIP" in html  # missing safety listed
