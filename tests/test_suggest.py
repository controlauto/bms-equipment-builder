"""1.5.0 suggestion engine, using entity naming patterns from the real plant."""

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.wizard import equipment_scopes, suggestions

CATALOG = load_catalog()


def ent(entity_id, label, unit=None):
    return {"entity_id": entity_id, "label": label, "unit": unit}


def by_tag(rows):
    return {r["tag"]: r for r in rows}


def test_scopes_from_id_name_and_controller():
    record = {"id": "rtu406", "name": "RTU-406", "controller": {"reference": "CV406"}}
    assert equipment_scopes(record) == {"rtu406", "cv406"}


def test_variant_suffix_matches_but_other_units_do_not():
    record = {"id": "hx405", "name": "HX-405", "template_id": "hx_steam"}
    entities = [
        ent(
            "sensor.boiler_room_hx405t_supply_water_temperature",
            "HX405T Supply Water Temperature",
            "°F",
        ),
        ent(
            "sensor.boiler_room_hx405t_supply_water_temperature_raw",
            "HX405T Supply Water Temperature Raw",
            "°F",
        ),
        ent("sensor.hx4051_supply_water_temperature", "HX4051 Supply Water Temperature", "°F"),
        ent("number.boiler_room_hx405t_proportional_gain", "HX405T Proportional Gain"),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    swt = rows["SWT"]
    assert [c["entity_id"] for c in swt["candidates"]] == [
        "sensor.boiler_room_hx405t_supply_water_temperature"
    ]  # raw signal and a different unit (hx4051) are excluded
    assert swt["unique"] and "unit °F" in swt["candidates"][0]["reasons"]


def test_controller_reference_finds_differently_named_controller():
    entities = [
        ent(
            "sensor.cv406_cooling_valve_return_reset_cv406_supply_air_temp",
            "CV406 Cooling Valve Return Reset CV406 Supply Air Temp",
            "°F",
        ),
        ent(
            "sensor.cv406_cooling_valve_return_reset_cv406_sat_setpoint",
            "CV406 Cooling Valve Return Reset CV406 SAT Setpoint",
            "°F",
        ),
    ]
    base = {"id": "rtu406", "name": "RTU-406", "template_id": "ahu_cool"}
    assert suggestions(base, CATALOG, entities, set()) == []
    rows = by_tag(
        suggestions({**base, "controller": {"reference": "CV406"}}, CATALOG, entities, set())
    )
    assert [c["entity_id"] for c in rows["SAT"]["candidates"]] == [entities[0]["entity_id"]]


def test_friendly_name_scope_for_generic_entity_ids():
    # HX-404 lives on generic DA controller IDs; only the friendly name carries the equipment.
    record = {"id": "hx404", "name": "HX-404", "template_id": "hx_steam"}
    entities = [
        ent("sensor.da_in_7", "DA HX-404 Supply Water Temp", "°F"),
        ent("sensor.da_in_6", "DA HX-404 Return Water Temp", "°F"),
        ent("sensor.da_in_5", "DA Spare Input", "°F"),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    assert rows["SWT"]["candidates"][0]["entity_id"] == "sensor.da_in_7"
    assert rows["RWT"]["candidates"][0]["entity_id"] == "sensor.da_in_6"


def test_reserved_and_setpoint_rules():
    record = {"id": "hx405", "name": "HX-405", "template_id": "hx_steam"}
    entities = [
        ent(
            "sensor.boiler_room_hx405t_effective_supply_setpoint",
            "HX405T Effective Supply Setpoint",
            "°F",
        ),
        ent(
            "sensor.boiler_room_hx405t_outdoor_air_temperature",
            "HX405T Outdoor Air Temperature",
            "°F",
        ),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    assert rows["WATER_SP"]["candidates"][0]["entity_id"].endswith("effective_supply_setpoint")
    assert "SWT" not in rows  # a setpoint is never offered for a feedback point
    reserved = {"sensor.boiler_room_hx405t_outdoor_air_temperature"}
    assert "OAT" not in by_tag(suggestions(record, CATALOG, entities, reserved))


def test_lessons_from_production_suggestions():
    """False positives seen on the real inventory on 2026-12-05 must not come back."""
    ahu = {"id": "ahu411", "name": "AHU-411", "template_id": "ahu_economizer"}
    speed = ent(
        "number.building_400_ahu411_supply_fan_vfd_speed", "AHU411 Supply Fan VFD Speed", "Hz"
    )
    assert "VFD_SPEED" not in by_tag(suggestions(ahu, CATALOG, [speed], set()))

    hx = {"id": "hx504", "name": "HX-504", "template_id": "hx_leadlag"}
    alarm_panel = ent(
        "binary_sensor.chiller_plant_industrial_alarm_panel_hx504_supply_high_temperature",
        "Industrial Alarm Panel HX504 Supply High Temperature",
    )
    assert "HIGH_TEMP_TRIP" not in by_tag(suggestions(hx, CATALOG, [alarm_panel], set()))

    hx503 = {"id": "hx503", "name": "HX-503", "template_id": "hx_leadlag"}
    settings = [
        ent("number.hx503_manual_steam_valve", "HX503 Manual Steam Valve", "%"),
        ent("number.hx503_steam_valve_maximum", "HX503 Steam Valve Maximum", "%"),
    ]
    assert "VALVE_CMD" not in by_tag(suggestions(hx503, CATALOG, settings, set()))

    ahu304 = {"id": "ahu304", "name": "AHU-304", "template_id": "ahu_economizer"}
    freeze = ent("binary_sensor.ahu304_freeze_alarm", "AHU304 Freeze Alarm")
    row = by_tag(suggestions(ahu304, CATALOG, [freeze], set()))["FREEZE_TRIP"]
    assert not row["unique"] and row["candidates"][0]["needs_review"]

    fan = ent("switch.ahu304_hxs_a304_fan_enable", "AHU304-HXs AHU-304 Supply Fan Enable")
    assert by_tag(suggestions(ahu304, CATALOG, [fan], set()))["SF_CMD"]["unique"]
