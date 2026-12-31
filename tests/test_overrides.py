"""1.21.0: output Auto/Manual override holds on reused P&IDs (BAS Wire Sheet sensors)."""

import json

import pytest

from custom_components.bms_equipment_builder import apply_patch, model, overrides, views
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import clean_record, template_by_id

CATALOG = load_catalog()
TEMPLATE = template_by_id(CATALOG, "ahu_economizer")

CARD = {
    "type": "custom:floorplan-card",
    "config": {
        "image": "/local/ahu.svg",
        "rules": [
            {"element": "sf", "entities": ["binary_sensor.fan_proof", "binary_sensor.enabled"]},
            {"element": "dmp_oa", "entity": "sensor.oa_damper"},
            {"element": "oa_val", "entity": "sensor.oa_damper"},
            {"element": "d_oa", "entities": ["binary_sensor.enabled", "sensor.oa_damper"]},
            {"elements": ["pump1", "p1_st"], "entity": "switch.dev_out1"},
            {"element": "sat_val", "entity": "sensor.sat"},
        ],
    },
}

SENSORS = {
    "sensor.dev_out1_mode": {
        "instance": 9,
        "output": 1,
        "software_mode": "auto",
        "hw_switch": "auto",
        "point_entity_id": "switch.dev_out1",
    },
    "sensor.dev_out4_mode": {
        "instance": 9,
        "output": 4,
        "software_mode": "auto",
        "hw_switch": "auto",
        "point_entity_id": "number.dev_out4",
    },
    "sensor.dev_out5_mode": {
        "instance": 9,
        "output": 5,
        "software_mode": "auto",
        "hw_switch": "auto",
        "point_entity_id": "number.dev_out5",
    },
}

RECORD = {
    "id": "unit_9",
    "name": "Unit 9",
    "template_id": "ahu_economizer",
    "bindings": {},
    "output_overrides": [{"mode_entity": "sensor.dev_out4_mode", "entities": ["sensor.oa_damper"]}],
}


def _ours(card):
    return [r for r in card["config"]["rules"] if overrides._is_ours(r)]


def test_same_entity_and_confirmed_links():
    found = overrides.links(RECORD, SENSORS, overrides.referenced(CARD))
    assert [(f["mode_entity"], f["source"]) for f in found] == [
        ("sensor.dev_out4_mode", "confirmed"),
        ("sensor.dev_out1_mode", "same entity"),
    ]  # OUT5 is neither shown nor confirmed: nothing is guessed


def test_hold_only_on_rules_showing_exactly_the_output():
    card, placed = overrides.apply(
        CARD, overrides.links(RECORD, SENSORS, overrides.referenced(CARD))
    )
    rules = {r["entity"]: r for r in _ours(card)}
    assert rules["sensor.dev_out4_mode"]["elements"] == ["dmp_oa", "oa_val"]  # not the d_oa duct
    assert rules["sensor.dev_out1_mode"]["elements"] == ["pump1", "p1_st"]
    rule = rules["sensor.dev_out1_mode"]
    assert rule["tap_action"] is False and rule["hover_action"] is False
    assert rule["state_action"]["service"] == "floorplan.execute"
    assert (
        "window.bwsOverride.bind(element, entity)"
        in rule["state_action"]["service_data"]["bws_override"]
    )
    assert len(placed) == 2
    assert len(CARD["config"]["rules"]) == 6  # the source card is untouched


def test_apply_is_idempotent():
    found = overrides.links(RECORD, SENSORS, overrides.referenced(CARD))
    once, _ = overrides.apply(CARD, found)
    twice, _ = overrides.apply(once, found)
    assert once == twice


def test_link_without_a_drawing_rule_is_not_placed():
    rec = {
        **RECORD,
        "output_overrides": [
            {"mode_entity": "sensor.dev_out5_mode", "entities": ["sensor.nowhere"]}
        ],
    }
    _card, placed = overrides.apply(CARD, overrides.links(rec, SENSORS, set()))
    assert placed == []


def _drawing():
    drawing = views.generic_drawing({**RECORD, "output_overrides": []}, TEMPLATE)
    return {**drawing, "floorplan_card": CARD}


@pytest.mark.parametrize(
    "operable,locked,expected", [(True, False, 2), (False, False, 0), (True, True, 0)]
)
def test_machine_view_places_holds_only_when_operable(operable, locked, expected):
    view = views.machine_view(
        RECORD,
        TEMPLATE,
        _drawing(),
        style="enhanced",
        operable=operable,
        locked=locked,
        overrides=SENSORS,
    )
    text = json.dumps(view)
    assert text.count('"bws_override"') == expected


def test_record_validation():
    base = {"id": "unit_9", "name": "Unit 9", "template_id": "ahu_economizer", "bindings": {}}
    ok = clean_record({**base, "output_overrides": RECORD["output_overrides"]}, CATALOG)
    assert ok["output_overrides"] == RECORD["output_overrides"]
    assert clean_record(base, CATALOG)["output_overrides"] == []
    for bad in (
        [{"mode_entity": "switch.x", "entities": ["sensor.a"]}],
        [{"mode_entity": "sensor.x", "entities": []}],
        [{"mode_entity": "sensor.x", "entities": ["sensor.a", "sensor.a"]}],
        [{"mode_entity": "sensor.x", "entities": ["sensor.a"]}] * 2,
        [{"mode_entity": "sensor.x", "entities": ["sensor.a"], "extra": 1}],
        "sensor.x",
    ):
        with pytest.raises(ValueError):
            clean_record({**base, "output_overrides": bad}, CATALOG)


def test_patch_replaces_the_list():
    merged = apply_patch({**RECORD, "revision": 2}, {"output_overrides": []})
    assert merged["output_overrides"] == []


def test_rule_must_show_exactly_the_linked_entities():
    # a fan drawn from enable + proof: linking those two makes the fan holdable, not the ducts
    card = {
        "config": {
            "rules": [
                {"element": "sf", "entities": ["binary_sensor.en", "binary_sensor.proof"]},
                {"element": "d_mx", "entities": ["binary_sensor.en"]},
                {"element": "d_oa", "entities": ["binary_sensor.en", "binary_sensor.proof", "x.y"]},
            ]
        }
    }
    link = {
        "mode_entity": "sensor.dev_out1_mode",
        "entities": ["binary_sensor.en", "binary_sensor.proof"],
    }
    _card, placed = overrides.apply(card, [link])
    assert placed[0]["elements"] == ["sf"]


def test_confirmed_link_can_name_its_symbols():
    card = {
        "config": {
            "rules": [
                {"element": "pipe_steam", "entity": "number.dev_out7"},
                {"element": "tv0", "entity": "number.dev_out7"},
                {"element": "tv0_val", "entity": "number.dev_out7"},
            ]
        }
    }
    link = {
        "mode_entity": "sensor.dev_out7_mode",
        "entities": ["number.dev_out7"],
        "elements": ["tv0", "tv0_val"],
    }
    _card, placed = overrides.apply(card, [link])
    assert placed[0]["elements"] == ["tv0", "tv0_val"]


def test_elements_are_validated():
    base = {"id": "unit_9", "name": "Unit 9", "template_id": "ahu_economizer", "bindings": {}}
    link = {"mode_entity": "sensor.x", "entities": ["sensor.a"], "elements": ["tv0", "tv0"]}
    assert clean_record({**base, "output_overrides": [link]}, CATALOG)["output_overrides"][0][
        "elements"
    ] == ["tv0"]
    for bad in ([], ["<script>"], "tv0"):
        with pytest.raises(ValueError):
            clean_record({**base, "output_overrides": [{**link, "elements": bad}]}, CATALOG)


def test_an_excluded_output_never_gets_a_hold():
    """Home Assistant itself writes some outputs: a Manual in the controller would not hold, so the
    engineer excludes them, and not even the same-entity rule places a hold there."""
    record = {
        **RECORD,
        "output_overrides": [
            {
                "mode_entity": "sensor.dev_out1_mode",
                "off": True,
                "reason": "HA automation writes OUT1",
            }
        ],
    }
    found = overrides.links(record, SENSORS, overrides.referenced(CARD))
    assert found == []
    card, placed = overrides.apply(CARD, found)
    assert placed == [] and _ours(card) == []


def test_exclusion_is_validated():
    base = {"id": "unit_9", "name": "Unit 9", "template_id": "ahu_economizer", "bindings": {}}
    off = {"mode_entity": "sensor.x", "off": True, "reason": "HA writes it"}
    assert clean_record({**base, "output_overrides": [off]}, CATALOG)["output_overrides"] == [off]
    for bad in (
        {"mode_entity": "sensor.x", "off": True},  # a reason is required
        {"mode_entity": "sensor.x", "off": False, "reason": "r"},
        {**off, "entities": ["sensor.a"]},
        {**off, "reason": "two\nlines"},
    ):
        with pytest.raises(ValueError):
            clean_record({**base, "output_overrides": [bad]}, CATALOG)


def test_linked_symbols_follow_the_output_while_not_in_auto():
    # the drawing shows the program's command and loop output; in Manual the symbol must show
    # the forced output instead, while proof stays real feedback
    card = {
        "type": "custom:floorplan-card",
        "config": {
            "rules": [
                {
                    "element": "tv0",
                    "entity": "sensor.hx_valve_1",
                    "state_action": {
                        "service": "floorplan.class_set",
                        "service_data": {
                            "class": "> return (Number(entity.state) > 1 ? 'valve open' "
                            "  : 'valve shut');"
                        },
                    },
                },
                {
                    "element": "pump1",
                    "entities": ["binary_sensor.hx_ct1_ok", "binary_sensor.hx_pump_1_command"],
                    "state_action": {
                        "service": "floorplan.class_set",
                        "service_data": {
                            "class": "> return (hass.states['binary_sensor.hx_ct1_ok'].state"
                            " === 'on' ? 'run' : "
                            "hass.states['binary_sensor.hx_pump_1_command'].state"
                            " === 'on' ? 'wait' : 'stop');"
                        },
                    },
                },
            ]
        },
    }
    found = [
        {
            "mode_entity": "sensor.c_out18_mode",
            "entities": ["sensor.hx_valve_1"],
            "source": "confirmed",
        },
        {
            "mode_entity": "sensor.c_out4_mode",
            "entities": ["binary_sensor.hx_ct1_ok", "binary_sensor.hx_pump_1_command"],
            "source": "confirmed",
        },
    ]
    new, placed = overrides.apply(card, found)
    assert len(placed) == 2
    valve, pump = new["config"]["rules"][0], new["config"]["rules"][1]
    assert valve["entities"] == ["sensor.hx_valve_1", "sensor.c_out18_mode"]
    assert "__e('sensor.hx_valve_1')" in valve["state_action"]["service_data"]["class"]
    js = pump["state_action"]["service_data"]["class"]
    assert "__e('binary_sensor.hx_pump_1_command')" in js
    assert "hass.states['binary_sensor.hx_ct1_ok'].state" in js  # proof is never replaced
    assert pump["entities"][-1] == "sensor.c_out4_mode"
    again, placed_again = overrides.apply(new, found)
    assert again == new and len(placed_again) == 2


def test_feedback_can_be_listed_explicitly():
    record = {
        "output_overrides": [
            {
                "mode_entity": "sensor.c_out1_mode",
                "entities": ["switch.a", "binary_sensor.b"],
                "feedback": ["binary_sensor.b"],
            }
        ]
    }
    assert model._output_overrides(record["output_overrides"])[0]["feedback"] == ["binary_sensor.b"]
    with pytest.raises(ValueError):
        model._output_overrides(
            [
                {
                    "mode_entity": "sensor.c_out1_mode",
                    "entities": ["switch.a"],
                    "feedback": ["switch.x"],
                }
            ]
        )


# --- candidates() and override_summary(): need Home Assistant's entity registry ---------------


def _mode_attrs(instance, output, point_entity, **extra):
    return {
        "instance": instance,
        "output": output,
        "software_mode": "auto",
        "hw_switch": "auto",
        "point_entity_id": point_entity,
        **extra,
    }


def _plant(hass):
    """Controller A holds the unit's SAT and OAT sensors and three outputs; controller B is
    another machine's. Each output has its BAS Wire Sheet Auto/Manual sensor."""
    from homeassistant.helpers import device_registry as dr, entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain="demo")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    ents = er.async_get(hass)
    a = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("demo", "a")})
    b = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("demo", "b")})
    for domain, uid, device in (
        ("sensor", "dev_sat", a),
        ("sensor", "dev_oat", a),
        ("switch", "dev_out1", a),
        ("number", "dev_out4", a),
        ("number", "dev_out5", a),
        ("number", "other_out1", b),
    ):
        ents.async_get_or_create(
            domain, "demo", uid, device_id=device.id, config_entry=entry, suggested_object_id=uid
        )
    # registered, but on no device
    ents.async_get_or_create("number", "demo", "loose_out", suggested_object_id="loose_out")
    # set out of output order, so the sort is exercised
    hass.states.async_set("sensor.dev_out5_mode", "auto", _mode_attrs(9, 5, "number.dev_out5"))
    hass.states.async_set(
        "sensor.dev_out1_mode",
        "auto",
        _mode_attrs(9, 1, "switch.dev_out1", point="OUT1", label="Supply fan", locked=True),
    )
    hass.states.async_set("sensor.dev_out4_mode", "auto", _mode_attrs(9, 4, "number.dev_out4"))
    hass.states.async_set("sensor.other_out1_mode", "auto", _mode_attrs(3, 1, "number.other_out1"))
    hass.states.async_set("sensor.loose_mode", "auto", _mode_attrs(1, 1, "number.loose_out"))
    hass.states.async_set("sensor.unmanaged", "12", {"instance": 9, "output": 2})  # not Wire Sheet


def _record(**extra):
    return {
        **RECORD,
        "bindings": {"SAT": {"entity_id": "sensor.dev_sat"}},
        "output_overrides": [
            {"mode_entity": "sensor.dev_out4_mode", "entities": ["sensor.oa_damper"]},
            {"mode_entity": "sensor.dev_out5_mode", "off": True, "reason": "HA writes OUT5"},
        ],
        **extra,
    }


OWN_OUTPUTS = ["sensor.dev_out1_mode", "sensor.dev_out4_mode", "sensor.dev_out5_mode"]


async def test_mode_sensors_are_only_wire_sheet_outputs(hass):
    _plant(hass)
    assert set(overrides.mode_sensors(hass)) == {
        *OWN_OUTPUTS,
        "sensor.other_out1_mode",
        "sensor.loose_mode",
    }
    assert overrides.mode_sensors(None) == {}


async def test_candidates_are_the_outputs_of_the_machines_own_controller(hass):
    _plant(hass)
    found = overrides.candidates(hass, _record(), overrides.mode_sensors(hass))
    # controller B and the device-less output are never offered; ordered by instance, output
    assert [c["mode_entity"] for c in found] == OWN_OUTPUTS
    out1, out4, out5 = found
    assert out1 == {
        "mode_entity": "sensor.dev_out1_mode",
        "point": "OUT1",
        "label": "Supply fan",
        "point_entity_id": "switch.dev_out1",
        "locked": True,
        "linked": False,
        "excluded": None,
    }
    assert out4["linked"] is True and out4["excluded"] is None
    assert out5["linked"] is False and out5["excluded"] == "HA writes OUT5"


async def test_candidates_follow_monitored_entities_too(hass):
    _plant(hass)
    record = _record(bindings={}, monitor_entities=[{"entity_id": "sensor.dev_oat"}])
    found = overrides.candidates(hass, record, overrides.mode_sensors(hass))
    assert [c["mode_entity"] for c in found] == OWN_OUTPUTS


async def test_no_candidates_without_a_registered_device(hass):
    _plant(hass)
    record = _record(bindings={"SAT": {"entity_id": "sensor.not_registered"}})
    assert overrides.candidates(hass, record, overrides.mode_sensors(hass)) == []


def _inv(**options):
    from types import SimpleNamespace

    return SimpleNamespace(options=options)


BOTH = ["sensor.dev_out4_mode", "sensor.dev_out1_mode"]  # confirmed first, then same entity


@pytest.mark.parametrize(
    "options,enabled,placed",
    [
        ({"settings_views": True}, True, BOTH),
        ({"settings_views": False}, False, []),
        ({}, False, []),
        ({"settings_views": True, "locked_equipment": "hx_1, unit_9"}, False, []),
        ({"settings_views": True, "locked_equipment": "hx_1 unit_99"}, True, BOTH),  # exact id
    ],
)
async def test_override_summary(hass, options, enabled, placed):
    from custom_components.bms_equipment_builder import override_summary

    _plant(hass)
    summary = override_summary(hass, _inv(**options), _record(), {"floorplan_card": CARD})
    assert summary["enabled"] is enabled
    assert [p["mode_entity"] for p in summary["placed"]] == placed
    # the review list is shown whether or not the page may operate the outputs
    assert [c["mode_entity"] for c in summary["candidates"]] == OWN_OUTPUTS


async def test_override_summary_without_a_floorplan_card(hass):
    from custom_components.bms_equipment_builder import override_summary

    _plant(hass)
    summary = override_summary(hass, _inv(settings_views=True), _record(), {})
    assert summary["enabled"] is True and summary["placed"] == []
    assert [c["mode_entity"] for c in summary["candidates"]] == OWN_OUTPUTS
