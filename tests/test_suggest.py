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
