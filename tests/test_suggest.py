"""1.5.0 suggestion engine, using entity naming patterns from the real plant."""

from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.wizard import equipment_scopes, suggestions

CATALOG = load_catalog()


def ent(entity_id, label, unit=None):
    return {"entity_id": entity_id, "label": label, "unit": unit}


def by_tag(rows):
    return {r["tag"]: r for r in rows}


def test_scopes_from_id_name_and_controller():
    record = {"id": "rtu76", "name": "RTU-76", "controller": {"reference": "CV76"}}
    assert equipment_scopes(record) == {"rtu76", "cv76"}


def test_variant_suffix_matches_but_other_units_do_not():
    record = {"id": "hx75", "name": "HX-75", "template_id": "hx_steam"}
    entities = [
        ent(
            "sensor.mech_room_hx75t_supply_water_temperature",
            "HX75T Supply Water Temperature",
            "°F",
        ),
        ent(
            "sensor.mech_room_hx75t_supply_water_temperature_raw",
            "HX75T Supply Water Temperature Raw",
            "°F",
        ),
        ent("sensor.hx751_supply_water_temperature", "HX751 Supply Water Temperature", "°F"),
        ent("number.mech_room_hx75t_proportional_gain", "HX75T Proportional Gain"),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    swt = rows["SWT"]
    assert [c["entity_id"] for c in swt["candidates"]] == [
        "sensor.mech_room_hx75t_supply_water_temperature"
    ]  # raw signal and a different unit (hx751) are excluded
    assert swt["unique"] and "unit °F" in swt["candidates"][0]["reasons"]


def test_controller_reference_finds_differently_named_controller():
    entities = [
        ent(
            "sensor.cv76_cooling_valve_reset_cv76_supply_air_temp",
            "CV76 Cooling Valve Reset CV76 Supply Air Temp",
            "°F",
        ),
        ent(
            "sensor.cv76_cooling_valve_reset_cv76_sat_setpoint",
            "CV76 Cooling Valve Reset CV76 SAT Setpoint",
            "°F",
        ),
    ]
    base = {"id": "rtu76", "name": "RTU-76", "template_id": "ahu_cool"}
    assert suggestions(base, CATALOG, entities, set()) == []
    rows = by_tag(
        suggestions({**base, "controller": {"reference": "CV76"}}, CATALOG, entities, set())
    )
    assert [c["entity_id"] for c in rows["SAT"]["candidates"]] == [entities[0]["entity_id"]]


def test_friendly_name_scope_for_generic_entity_ids():
    # HX-74 lives on generic PLC controller IDs; only the friendly name carries the equipment.
    record = {"id": "hx74", "name": "HX-74", "template_id": "hx_steam"}
    entities = [
        ent("sensor.plc_in_7", "PLC HX-74 Supply Water Temp", "°F"),
        ent("sensor.plc_in_6", "PLC HX-74 Return Water Temp", "°F"),
        ent("sensor.plc_in_5", "PLC Spare Input", "°F"),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    assert rows["SWT"]["candidates"][0]["entity_id"] == "sensor.plc_in_7"
    assert rows["RWT"]["candidates"][0]["entity_id"] == "sensor.plc_in_6"


def test_reserved_and_setpoint_rules():
    record = {"id": "hx75", "name": "HX-75", "template_id": "hx_steam"}
    entities = [
        ent(
            "sensor.mech_room_hx75t_effective_supply_setpoint",
            "HX75T Effective Supply Setpoint",
            "°F",
        ),
        ent(
            "sensor.mech_room_hx75t_outdoor_air_temperature",
            "HX75T Outdoor Air Temperature",
            "°F",
        ),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    assert rows["WATER_SP"]["candidates"][0]["entity_id"].endswith("effective_supply_setpoint")
    assert "SWT" not in rows  # a setpoint is never offered for a feedback point
    # A building OAT already bound elsewhere may be shared; other points may not.
    reserved = {
        "sensor.mech_room_hx75t_outdoor_air_temperature",
        "sensor.mech_room_hx75t_effective_supply_setpoint",
    }
    rows = by_tag(suggestions(record, CATALOG, entities, reserved))
    assert "shared with other equipment" in rows["OAT"]["candidates"][0]["reasons"]
    assert "WATER_SP" not in rows


def test_monitoring_list_extends_scope():
    """An entity the engineer listed for monitoring is in scope even with a generic name."""
    record = {
        "id": "rtu76",
        "name": "RTU-76",
        "template_id": "ahu_cool",
        "monitor_entities": [{"entity_id": "sensor.site_oat", "label": "Site OAT"}],
    }
    entities = [
        ent("sensor.site_oat", "Site OAT", "°F"),
        ent("sensor.other_oat", "Other OAT", "°F"),
    ]
    rows = by_tag(suggestions(record, CATALOG, entities, set()))
    oat = rows["OAT"]
    assert [c["entity_id"] for c in oat["candidates"]] == ["sensor.site_oat"]
    assert "listed in this equipment's monitoring" in oat["candidates"][0]["reasons"]


def test_lessons_from_production_suggestions():
    """False positives seen on the real inventory on 2026-12-05 must not come back."""
    ahu = {"id": "ahu71", "name": "AHU-71", "template_id": "ahu_economizer"}
    speed = ent("number.bldg_a_ahu71_supply_fan_vfd_speed", "AHU71 Supply Fan VFD Speed", "Hz")
    assert "VFD_SPEED" not in by_tag(suggestions(ahu, CATALOG, [speed], set()))

    hx = {"id": "hx77", "name": "HX-77", "template_id": "hx_leadlag"}
    alarm_panel = ent(
        "binary_sensor.plant_industrial_alarm_panel_hx77_supply_high_temperature",
        "Industrial Alarm Panel HX77 Supply High Temperature",
    )
    assert "HIGH_TEMP_TRIP" not in by_tag(suggestions(hx, CATALOG, [alarm_panel], set()))

    hx73 = {"id": "hx73", "name": "HX-73", "template_id": "hx_leadlag"}
    settings = [
        ent("number.hx73_manual_steam_valve", "HX73 Manual Steam Valve", "%"),
        ent("number.hx73_steam_valve_maximum", "HX73 Steam Valve Maximum", "%"),
    ]
    assert "VALVE_CMD" not in by_tag(suggestions(hx73, CATALOG, settings, set()))

    ahu72 = {"id": "ahu72", "name": "AHU-72", "template_id": "ahu_economizer"}
    freeze = ent("binary_sensor.ahu72_freeze_alarm", "AHU72 Freeze Alarm")
    row = by_tag(suggestions(ahu72, CATALOG, [freeze], set()))["FREEZE_TRIP"]
    assert not row["unique"] and row["candidates"][0]["needs_review"]

    fan = ent("switch.ahu72_ctl_a72_fan_enable", "AHU72-CTL AHU-72 Supply Fan Enable")
    assert by_tag(suggestions(ahu72, CATALOG, [fan], set()))["SF_CMD"]["unique"]
