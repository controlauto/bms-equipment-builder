"""1.5.0 fault detection rules, with scenarios modelled on the real plant."""

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.insights import (
    SETTLE_S,
    WARMUP_S,
    analyze,
    safety_coverage,
    summarize,
)
from custom_components.bms_equipment_builder.model import clean_record, template_by_id

CATALOG = load_catalog()
LONG = 3 * 3600


def record(template_id, **tags):
    rec = {
        "id": "unit_1",
        "name": "Unit 1",
        "template_id": template_id,
        "bindings": {tag: {"entity_id": f"sensor.unit_1_{tag.lower()}"} for tag in tags},
    }
    rec = clean_record(rec, CATALOG)
    states = {
        f"sensor.unit_1_{tag.lower()}": {
            "state": str(value[0] if isinstance(value, tuple) else value),
            "unit": None,
            "age": 5,
            "changed": value[1] if isinstance(value, tuple) else LONG,
        }
        for tag, value in tags.items()
    }
    return rec, template_by_id(CATALOG, template_id), states


def rules(rec, tpl, states):
    return [f["rule"] for f in analyze(rec, tpl, states)]


def test_open_circuit_sensor_is_flagged_and_mutes_process_rules():
    # Unwired sensor: both temperatures at -40 °F, pumps off.
    rec, tpl, st = record("hx_leadlag", SWT=-40, RWT=-40, WATER_SP=67, PUMP_A_PROOF="off")
    found = analyze(rec, tpl, st)
    assert [f["rule"] for f in found] == ["sensor_implausible", "sensor_implausible"]
    assert "open or unwired" in found[0]["detail"]


def test_healthy_running_hx_has_no_findings():
    # Healthy unit: pump proven with current, supply near setpoint.
    rec, tpl, st = record(
        "hx_steam",
        SWT=139.3,
        RWT=132.3,
        WATER_SP=137.5,
        VALVE_CMD=48,
        PUMP_A_CMD="on",
        PUMP_A_PROOF="on",
        PUMP_A_AMPS=7.97,
    )
    assert rules(rec, tpl, st) == []


def test_cold_start_is_not_a_capacity_fault_until_warmup_elapsed():
    tags = dict(SWT=110, WATER_SP=137.5, VALVE_CMD=99, PUMP_A_PROOF=("on", WARMUP_S - 60))
    rec, tpl, st = record("hx_steam", **tags)
    assert rules(rec, tpl, st) == []
    tags["PUMP_A_PROOF"] = ("on", WARMUP_S + 60)
    rec, tpl, st = record("hx_steam", **tags)
    assert rules(rec, tpl, st) == ["hx_capacity"]


def test_overheat_reversed_delta_t_and_both_pumps():
    rec, tpl, st = record(
        "hx_leadlag",
        SWT=160,
        RWT=170,
        WATER_SP=137.5,
        VALVE_CMD=40,
        PUMP_A_PROOF="on",
        PUMP_B_PROOF="on",
        LEAD=2,
    )
    assert sorted(rules(rec, tpl, st)) == [
        "both_pumps_running",
        "hx_overheat",
        "hx_reversed_delta_t",
    ]
    severities = [f["severity"] for f in analyze(rec, tpl, st)]
    assert severities == sorted(severities, key=["critical", "warning", "info"].index)


def test_command_and_proof_disagreement_needs_to_persist():
    rec, tpl, st = record("hx_leadlag", PUMP_A_CMD=("on", SETTLE_S - 10), PUMP_A_PROOF="off")
    assert rules(rec, tpl, st) == []
    rec, tpl, st = record("hx_leadlag", PUMP_A_CMD="on", PUMP_A_PROOF="off")
    assert rules(rec, tpl, st) == ["command_without_proof"]
    rec, tpl, st = record("hx_leadlag", PUMP_B_CMD="off", PUMP_B_PROOF="on")
    assert rules(rec, tpl, st) == ["proof_without_command"]


def test_proof_versus_current():
    rec, tpl, st = record("hx_leadlag", PUMP_A_PROOF="on", PUMP_A_AMPS=0.0)
    assert rules(rec, tpl, st) == ["proof_without_current"]
    rec, tpl, st = record("hx_leadlag", PUMP_B_PROOF="off", PUMP_B_AMPS=4.4)
    assert rules(rec, tpl, st) == ["current_without_proof"]


def test_safety_trip_is_critical_and_coverage_lists_missing():
    rec, tpl, st = record("steam_da", LOW_LOW_LEVEL="on", DA_LEVEL=12)
    found = analyze(rec, tpl, st)
    assert found[0]["rule"] == "safety_active" and found[0]["severity"] == "critical"
    cov = safety_coverage(rec, tpl)
    assert cov == {
        "total": 3,
        "mapped": 1,
        "missing": ["HIGH_PRESSURE", "BURNER_FAULT"],
        "not_applicable": [],
    }


def test_mixed_air_range_only_with_airflow():
    tags = dict(MAT=95, OAT=50, RAT=72, SF_PROOF="on")
    rec, tpl, st = record("ahu_economizer", **tags)
    assert rules(rec, tpl, st) == ["ahu_mixed_air_range"]
    rec, tpl, st = record("ahu_economizer", **{**tags, "SF_PROOF": "off"})
    assert rules(rec, tpl, st) == []


def test_reviewed_limits_become_live_checks():
    rec, tpl, st = record("hx_leadlag", SWT=190)
    rec["bindings"]["SWT"]["unit_verified"] = True
    rec["alarm_reviews"] = {"SWT": {"low": 100, "high": 180}}
    found = analyze(rec, tpl, st)
    assert [f["rule"] for f in found] == ["reviewed_limit"]
    assert found[0]["detail"] == "190 °F > 180 °F."


def test_archived_and_unknown_states_are_quiet():
    rec, tpl, st = record("hx_leadlag", SWT="unavailable", PUMP_A_CMD="on", PUMP_A_PROOF="unknown")
    assert rules(rec, tpl, st) == []
    rec, tpl, st = record("hx_leadlag", SWT=-40)
    assert analyze(dict(rec, archived=True), tpl, st) == []


def test_summary_counts():
    rec, tpl, st = record("steam_da", LOW_LOW_LEVEL="on", DA_LEVEL=150)
    result = summarize(analyze(rec, tpl, st), safety_coverage(rec, tpl))
    assert result["counts"] == {"critical": 1, "warning": 1, "info": 0}
    assert result["safety"]["mapped"] == 1
