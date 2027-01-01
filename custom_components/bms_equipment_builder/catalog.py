"""Versioned BMS equipment and native BAS block references."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).parent

VERSION = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["version"]

PROTOCOLS = {
    "unassigned": {"label": "Unassigned", "fields": []},
    "ha_entity": {"label": "Existing HA entity", "fields": []},
    "bacnet_ip": {
        "label": "BACnet/IP",
        "fields": ["device_instance", "object_type", "object_instance", "property"],
    },
    "modbus_tcp": {
        "label": "Modbus TCP",
        "fields": [
            "unit_id",
            "function_code",
            "register_address",
            "data_type",
            "byte_order",
            "word_order",
        ],
    },
    "modbus_rtu": {
        "label": "Modbus RTU",
        "fields": [
            "unit_id",
            "function_code",
            "register_address",
            "data_type",
            "byte_order",
            "word_order",
        ],
    },
    "mqtt": {"label": "MQTT", "fields": ["topic", "payload_path", "qos"]},
    "esphome": {"label": "ESPHome", "fields": ["device_name", "point_name"]},
    "snmp": {"label": "SNMP", "fields": ["oid", "version"]},
    "bas_wiresheet": {"label": "BAS Wire Sheet", "fields": ["sheet_id", "block_id", "port"]},
}

VARIANTS = [
    (
        "ahu_heat",
        "AHU · Heating",
        "air_handling_unit",
        ["fan_proof", "heating_valve", "freeze_protection", "filter_dp_alarm"],
        "Prove supply airflow before heating. Modulate heating against the "
        "approved discharge setpoint. Independent freeze and high-static "
        "safeties override supervisory demand.",
        ("CLG_VALVE",),
    ),
    (
        "ahu_cool",
        "AHU · Cooling",
        "air_handling_unit",
        ["fan_proof", "cooling_valve", "filter_dp_alarm"],
        "Prove fan operation before cooling. Apply equipment-approved cooling "
        "permissives and compressor/valve limits. Verify condensate and "
        "low-temperature protections.",
        ("HTG_VALVE",),
    ),
    (
        "ahu_economizer",
        "AHU · Economizer",
        "air_handling_unit",
        ["fan_proof", "economizer", "heating_valve", "cooling_valve", "freeze_protection"],
        "Evaluate outdoor/return air conditions, minimum ventilation and "
        "mixed-air limits. Coordinate heating and cooling with economizer "
        "demand and independent safeties.",
        (),
    ),
    (
        "ahu_vav",
        "AHU · Variable Air Volume",
        "air_handling_unit",
        ["fan_proof", "duct_static_reset", "sat_reset", "filter_dp_alarm", "freeze_protection"],
        "Reset duct static and supply-air targets against validated terminal "
        "requests. Prove airflow and retain independent high-static and freeze "
        "safeties.",
        (),
    ),
    (
        "ahu_constant",
        "AHU · Constant Volume",
        "air_handling_unit",
        ["fan_proof", "heating_valve", "cooling_valve", "filter_dp_alarm"],
        "Operate at the validated airflow mode; coordinate supply-air "
        "temperature with fan proof, ventilation and occupied scheduling.",
        (),
    ),
    (
        "vav_reheat",
        "VAV · Hot Water Reheat",
        "perimeter_heat",
        ["vav_reheat", "range_check"],
        "Validate airflow and discharge sensors, occupied minimum flow, cooling "
        "airflow reset and reheat sequence. Preserve terminal limits.",
        (),
    ),
    (
        "hx_steam",
        "HX · Steam to Water",
        "heat_exchanger",
        ["hx_steam", "oa_reset", "lead_lag_pumps", "range_check"],
        "Water temperature reset, pump proof, valve modulation and post-run. "
        "Independent overtemperature protection, steam condensate drainage and "
        "local safety chain are commissioning requirements.",
        (),
    ),
    (
        "hx_water",
        "HX · Water to Water",
        "heat_exchanger",
        ["oa_reset", "heating_valve", "fan_proof", "range_check"],
        "Verify primary and secondary flow; modulate thermal exchange toward "
        "the reviewed temperature target. Check approach temperature, flow and "
        "proof.",
        (),
    ),
    (
        "hx_leadlag",
        "HX · Lead/Lag Pumps",
        "heat_exchanger",
        ["lead_lag_pumps", "oa_reset", "heating_valve", "alarm"],
        "Rotate lead selection under a reviewed schedule, fail over on proof "
        "loss, and only enable the valve with valid pump proof.",
        (),
    ),
    (
        "pump_single",
        "Pump · Single",
        "hydronic_pump_group",
        ["fan_proof", "pump_dp_control", "range_check"],
        "Start on validated demand, prove running, modulate if equipped with a "
        "drive and preserve motor protections.",
        ("P2", "P3"),
    ),
    (
        "pump_duplex",
        "Pump · Duplex",
        "hydronic_pump_group",
        ["lead_lag_pumps", "pump_dp_control", "hydronic_dp_reset"],
        "Rotate lead/lag, prove the lead unit, stage the lag unit on demand and "
        "fail over only within approved motor and hydraulic limits.",
        ("P3",),
    ),
    (
        "pump_triplex",
        "Pump · Triplex",
        "hydronic_pump_group",
        ["lead_lag_pumps", "trim_respond", "pump_dp_control"],
        "Define three-pump staging and runtime rotation in the reviewed "
        "engineering plan. Validate each motor's permissives, failure recovery "
        "and hydraulic limits.",
        (),
    ),
    (
        "pump_vfd",
        "Pump · Variable Speed",
        "hydronic_pump_group",
        ["pump_dp_control", "hydronic_dp_reset", "range_check"],
        "Maintain differential pressure with validated demand reset and "
        "approved speed bounds. Retain independent overload and minimum-flow "
        "protection.",
        ("P2", "P3"),
    ),
    (
        "chiller_primary_secondary",
        "Chiller Plant · Primary/Secondary",
        "chilled_water_plant",
        ["fan_proof", "trim_respond", "range_check", "alarm"],
        "Coordinate primary and secondary pump proof, chiller availability and "
        "load staging. Preserve OEM minimum flow, anti-recycle and "
        "refrigeration safeties.",
        (),
    ),
    (
        "chiller_variable_primary",
        "Chiller Plant · Variable Primary",
        "chilled_water_plant",
        ["pump_dp_control", "hydronic_dp_reset", "trim_respond", "range_check"],
        "Coordinate variable flow with capacity and OEM flow limits. Confirm "
        "minimum flow and bypass sequence before commissioning.",
        (),
    ),
    (
        "tower_single",
        "Cooling Tower · Single Cell",
        "cooling_tower",
        ["fan_proof", "pi", "freeze_protection"],
        "Control condenser-water temperature within validated limits. Verify "
        "makeup, sump level, fan protection, freeze protections and water "
        "treatment.",
        (),
    ),
    (
        "tower_multi",
        "Cooling Tower · Multi-Cell",
        "cooling_tower",
        ["lead_lag_pumps", "trim_respond", "pi", "freeze_protection"],
        "Stage cells and fans according to capacity and approved conditions. "
        "Validate water distribution and minimum flow across enabled cells.",
        (),
    ),
    (
        "tower_vfd",
        "Cooling Tower · VFD Fan",
        "cooling_tower",
        ["pi", "fan_proof", "freeze_protection", "range_check"],
        "Modulate fan speed against condenser-water temperature while "
        "respecting OEM speed limits, low-temperature protection and fan proof.",
        (),
    ),
    (
        "perimeter_zone",
        "Perimeter Heat · Zone",
        "perimeter_heat",
        ["heating_valve", "hysteresis", "range_check"],
        "Map room sensor, occupancy, heating target and actuator proof. "
        "Validate the zone valve sequence and limits.",
        (),
    ),
    (
        "perimeter_reset",
        "Perimeter Heat · Weather Reset",
        "perimeter_heat",
        ["oa_reset", "heating_valve", "range_check"],
        "Apply a reviewed outdoor-air reset curve and zone demand. Validate "
        "upper/lower temperature limits and local safety devices.",
        (),
    ),
    (
        "steam_boiler",
        "Steam Plant · Boiler Monitoring",
        "steam_deaerator",
        ["range_check", "alarm", "activity_monitor"],
        "Monitor pressure, burner proof and independent safety statuses. Boiler "
        "and burner safety control remain in the approved dedicated controller.",
        (),
    ),
    (
        "steam_da",
        "Steam Plant · Deaerator",
        "steam_deaerator",
        ["range_check", "alarm", "hysteresis"],
        "Observe DA level, pressure, temperature, water supply and independent "
        "low-low protections. Validate calibration and alarms before any field "
        "action.",
        (),
    ),
    (
        "steam_feedwater",
        "Steam Plant · Feedwater Pumps",
        "steam_deaerator",
        ["lead_lag_pumps", "fan_proof", "alarm"],
        "Verify feedwater pump proof, level demand and independent low-water "
        "interlocks. Define approved lead/lag and recovery sequence in "
        "commissioning.",
        (),
    ),
    (
        "vfd_monitor",
        "VFD · Monitoring",
        "vfd",
        ["fan_proof", "range_check", "activity_monitor"],
        "Monitor drive state, actual speed, current and faults. Validate motor "
        "protection and communication quality.",
        (),
    ),
    (
        "vfd_speed",
        "VFD · Speed Control Design",
        "vfd",
        ["pi", "limit", "fan_proof", "on_delay", "off_delay"],
        "Review speed reference, measured speed, run proof, minimum and maximum "
        "limits and motor protection. Control design remains unbound.",
        (),
    ),
    (
        "alarm_fdd",
        "Alarm & Fault Detection",
        "alarm_fdd",
        ["alarm", "range_check", "compare", "hysteresis", "activity_monitor"],
        "Validate stale data, sensor plausibility, command/proof mismatch, "
        "priority, delay, acknowledgement and commissioning suppression.",
        (),
    ),
    (
        "ups_sdu500",
        "UPS · SolaHD SDU500 (ESP32 USB)",
        "ups",
        ["alarm", "range_check", "activity_monitor"],
        "The UPS feeds the protected load from the utility and transfers to battery by itself. "
        "An ESP32-S3 reads it by USB. Settings are changed one at a time: select, stage, arm "
        "for 30 seconds, apply, and verify the value read back.",
        (),
    ),
    (
        "ups_apc_smt",
        "UPS · APC Smart-UPS (BACnet)",
        "ups",
        ["alarm", "range_check", "activity_monitor"],
        "The UPS feeds the protected load from the utility and transfers to battery by itself. "
        "Its network card publishes it over BACnet. Settings that Home Assistant can write go "
        "directly to the UPS, one value at a time.",
        (),
    ),
]

DIAGRAMS = {
    "air_handling_unit": [
        "Outside / return air",
        "Mixing dampers",
        "Heating / cooling coils",
        "Supply fan",
        "Supply air",
    ],
    "heat_exchanger": [
        "Primary source",
        "Heat exchanger",
        "Supply water",
        "Circulation pumps",
        "Return water",
    ],
    "hydronic_pump_group": [
        "Suction header",
        "Pump bank",
        "Discharge header",
        "System load",
        "Return",
    ],
    "chilled_water_plant": [
        "Chiller bank",
        "CHW supply",
        "Distribution pumps",
        "Building load",
        "CHW return",
    ],
    "cooling_tower": ["Condenser return", "Tower cell", "Fan / VFD", "Sump", "Condenser supply"],
    "steam_deaerator": [
        "Condensate return",
        "DA tank",
        "Feedwater pumps",
        "Boiler",
        "Steam header",
    ],
    "perimeter_heat": ["Heating loop", "Zone valve", "Terminal unit", "Zone sensor", "Return"],
    "vfd": ["Run permissive", "Drive", "Motor", "Speed / current", "Load"],
    "ups": ["Utility", "Charger / battery", "Inverter", "Transfer", "Protected load"],
    "alarm_fdd": ["Point quality", "Fault logic", "Delay", "Alarm panel", "Acknowledgement"],
}


def point(tag, label, data_type, unit, role="feedback"):
    return {
        "tag": tag,
        "label": label,
        "data_type": data_type,
        "engineering_unit": unit,
        "role": role,
    }


def _extras(family, variant):
    if variant == "ups_apc_smt":
        return [
            point("INPUT_V", "Input voltage", "analog", "V"),
            point("INPUT_HZ", "Input frequency", "analog", "Hz"),
            point("OUTPUT_V", "Output voltage", "analog", "V"),
            point("OUTPUT_HZ", "Output frequency", "analog", "Hz"),
            point("OUTPUT_A", "Output current", "analog", "A"),
            point("LOAD_W_PCT", "Output load (W)", "analog", "%"),
            point("LOAD_VA_PCT", "Output load (VA)", "analog", "%"),
            point("BATT_CHARGE", "Battery charge", "analog", "%"),
            point("BATT_V", "Battery voltage", "analog", "V"),
            point("BATT_TEMP", "Battery temperature", "analog", "°F"),
            point("RUNTIME_LEFT", "Runtime remaining", "analog", "s"),
            point("COMM_LOSS", "UPS communication lost", "binary", None, "status"),
            point("ON_BATTERY", "On battery", "binary", None, "status"),
            point("LOW_BATTERY", "Low battery", "binary", None, "status"),
            point("BATT_REPLACE", "Battery replacement required", "binary", None, "status"),
            point("BATT_DISCONNECTED", "Battery disconnected", "binary", None, "status"),
            point("CHARGER_FAULT", "Battery charger fault", "binary", None, "status"),
            point("OVERLOAD", "Overload", "binary", None, "status"),
            point("SELF_TEST_FAILED", "Self-test failed", "binary", None, "status"),
            point("UPS_ALARM", "UPS alarm", "binary", None, "status"),
        ]
    if family == "ups":
        return [
            point("INPUT_V", "Input voltage", "analog", "V"),
            point("OUTPUT_V", "Output voltage", "analog", "V"),
            point("INPUT_HZ", "Input frequency", "analog", "Hz"),
            point("OUTPUT_HZ", "Output frequency", "analog", "Hz"),
            point("OUTPUT_A", "Output current", "analog", "A"),
            point("POWER_W", "Active power", "analog", "W"),
            point("LOAD_PCT", "UPS load", "analog", "%"),
            point("BATT_CHARGE", "Battery charge", "analog", "%"),
            point("BATT_V", "Battery voltage", "analog", "V"),
            point("UPS_TEMP", "UPS temperature", "analog", "°F"),
            point("USB_LINK", "USB communication", "binary", None, "status"),
            point("AC_PRESENT", "Utility present", "binary", None, "status"),
            point("ON_BATTERY", "On battery", "binary", None, "status"),
            point("LOW_BATTERY", "Low battery", "binary", None, "status"),
            point("BATT_REPLACE", "Battery replacement required", "binary", None, "status"),
            point("OVERLOAD", "Overload", "binary", None, "status"),
            point("OVERTEMP", "Overtemperature", "binary", None, "status"),
            point("INTERNAL_FAULT", "Internal failure", "binary", None, "status"),
            point("SHUTDOWN", "Shutdown imminent", "binary", None, "status"),
            point("LOW_TRANSFER", "Low transfer voltage", "analog", "V", "status"),
            point("HIGH_TRANSFER", "High transfer voltage", "analog", "V", "status"),
            point("LOW_BATT_LIMIT", "Low battery limit", "analog", "%", "status"),
        ]
    if family == "vfd":
        return [
            point("RUN_CMD", "Drive run command", "binary", None, "command"),
            point("RUN_PROOF", "Drive run proof", "binary", None),
            point("SPEED_CMD", "Speed reference", "analog", "%", "command"),
            point("SPEED_FB", "Actual speed", "analog", "Hz"),
            point("CURRENT", "Motor current", "analog", "A"),
            point("DRIVE_FAULT", "Drive fault", "binary", None, "status"),
            point("RUNTIME", "Drive runtime", "analog", "h", "status"),
        ]
    result = []
    if variant == "ahu_vav":
        result += [
            point("DUCT_STATIC", "Duct static pressure", "analog", "inH₂O"),
            point("DUCT_STATIC_SP", "Duct pressure target", "analog", "inH₂O", "setpoint"),
            point("VAV_REQUESTS", "Terminal pressure requests", "analog", None, "status"),
        ]
    if variant == "vav_reheat":
        result += [
            point("AIRFLOW", "Airflow", "analog", "cfm"),
            point("DAT", "Discharge air temperature", "analog", "°F"),
            point("COOL_SP", "Cooling target", "analog", "°F", "setpoint"),
            point("HEAT_SP", "Heating target", "analog", "°F", "setpoint"),
        ]
    if family == "heat_exchanger":
        result += [point("OAT", "Outdoor air temperature", "analog", "°F")]
    if variant == "tower_multi":
        result += [
            point("CELL2_PROOF", "Second cell fan proof", "binary", None),
            point("CELL2_FAULT", "Second cell fault", "binary", None, "status"),
        ]
    if variant == "steam_feedwater":
        result += [point("FW_PUMP2_PROOF", "Second feedwater pump proof", "binary", None)]
    return result


def load_catalog():
    library = json.loads((ROOT / "point_library.json").read_text(encoding="utf-8"))
    blocks = json.loads((ROOT / "block_catalog.json").read_text(encoding="utf-8"))
    families = {x["equipment_type"]: x for x in library["equipment_templates"]}
    templates = []
    for key, name, family, logic, sequence, exclude in VARIANTS:
        source = families.get(family, {"points": [], "acceptance_tests": []})
        points = [
            {k: p[k] for k in ("tag", "label", "data_type", "engineering_unit", "role")}
            for p in source["points"]
            if not any(p["tag"] == x or p["tag"].startswith(x + "_") for x in exclude)
        ] + _extras(family, key)
        if family == "air_handling_unit":
            points += [point("SAT_SP", "Supply air temperature target", "analog", "°F", "setpoint")]
            if any(p["tag"] == "HTG_VALVE_CMD" for p in points):
                points += [
                    point("PREHEAT_TEMP", "Air temperature after preheat coil", "analog", "°F")
                ]
            if any(p["tag"] == "OA_DAMPER" for p in points):
                points += [
                    point("EA_DAMPER", "Exhaust / spill air damper feedback", "analog", "%"),
                    point("MIN_OA_SP", "Minimum outdoor air position", "analog", "%", "setpoint"),
                ]
        tags = set()
        points = [p for p in points if not (p["tag"] in tags or tags.add(p["tag"]))]
        tests = [t["description"] for t in source["acceptance_tests"]]
        if family == "ups":
            tests = [
                "Compare input and output voltage with a meter",
                "Confirm which load is fed from this UPS",
                "Prove the on battery and utility restored indications",
                "Confirm communication recovers after the cable is reconnected",
                "Check the battery age and the replacement date",
            ]
        elif not tests:
            tests = [
                "Validate point identity and units",
                "Prove drive run and fault feedback",
                "Validate motor protection",
                "Verify simulated speed control",
            ]
        templates.append(
            {
                "id": key,
                "name": name,
                "family": family,
                "points": points,
                "sequence": sequence,
                "logic": logic,
                "diagram": DIAGRAMS[family],
                "alarms": [
                    "Communication / stale data",
                    "Sensor plausibility",
                    "Command / proof disagreement",
                    "Equipment-specific independent safety status",
                ],
                "trends": [p["tag"] for p in points if p["data_type"] == "analog"],
                "tests": [{"id": f"T{i + 1}", "description": desc} for i, desc in enumerate(tests)],
            }
        )
    return {
        "version": VERSION,
        "project": "HA-BMS",
        "templates": templates,
        "protocols": PROTOCOLS,
        "blocks": blocks["blocks"],
        "bas_version": blocks["version"],
    }
