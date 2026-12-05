"""Portable process schematics for native, monitoring-only Lovelace panels."""

from base64 import b64encode
from html import escape

# Symbols are centered on their local process coordinates.
SYMBOLS = {
    "pump": '<circle r="19"/><path d="m-10 -13 24 13-24 13z"/>',
    "fan": '<circle r="20"/><path d="M0 0q-24-21-5-16zM0 0q29-7 18 7zM0 0q-6 29-15 12z"/>',
    "valve": '<path d="m-19-10 38 20v-20l-38 20zM0 0v-19m-10 0a10 10 0 0 1 20 0z"/>',
    "coil": (
        '<rect x="-23" y="-15" width="46" height="30"/><path d="m-20 8 9-16 10 16 10-16 10 16"/>'
    ),
    "tank": '<rect x="-20" y="-22" width="40" height="44" rx="9"/><path d="M-19 5h38"/>',
    "sensor": '<circle r="16"/><path d="M-15 0h30"/>',
    "drive": '<rect x="-22" y="-17" width="44" height="34"/><path d="m-15 9 30-18"/>',
}
# Each station has an instrument symbol, heading and candidate point tags, in display order.
FAMILIES = {
    "air_handling_unit": [
        ("valve", "Air mixing", "OAT OA_DAMPER MAT"),
        ("coil", "Coil section", "HTG_VALVE_CMD CLG_VALVE_CMD"),
        ("fan", "Supply fan", "SF_CMD SF_PROOF VFD_SPEED"),
        ("sensor", "Supply duct", "SAT FILTER_DP DUCT_STATIC"),
    ],
    "chilled_water_plant": [
        ("coil", "Chiller", "CHILLER_RUN CHILLER_CAPACITY"),
        ("pump", "Distribution", "PRIMARY_PROOF SECONDARY_PROOF"),
        ("sensor", "Chilled water", "CHWS CHWR CHW_DP"),
    ],
    "cooling_tower": [
        ("sensor", "Condenser water", "CWR WB"),
        ("fan", "Tower fan", "FAN_PROOF SPEED_FB CELL2_PROOF"),
        ("tank", "Basin", "SUMP_LEVEL MAKEUP_STATUS"),
        ("sensor", "Water supply", "CWS FREEZE_STATUS"),
    ],
    "perimeter_heat": [
        ("sensor", "Demand", "HEAT_DEMAND AIRFLOW ZONE_SP"),
        ("valve", "Terminal", "ACTUATOR_FB DAT"),
        ("sensor", "Zone", "ZONE_TEMP OCCUPANCY ZONE_FAULT"),
    ],
    "steam_deaerator": [
        ("tank", "Deaerator", "DA_LEVEL DA_TEMP DA_PRESSURE"),
        ("pump", "Feedwater", "FEEDWATER_PROOF FW_PUMP2_PROOF"),
        ("coil", "Boiler", "BOILER_PROOF BURNER_FAULT STEAM_PRESSURE"),
    ],
    "vfd": [
        ("sensor", "Permissive", "RUN_CMD DRIVE_FAULT"),
        ("drive", "Drive", "SPEED_CMD SPEED_FB"),
        ("sensor", "Motor", "RUN_PROOF CURRENT RUNTIME"),
    ],
    "alarm_fdd": [
        ("sensor", "Quality", "COMM_LOSS STALE_DATA SENSOR_INVALID"),
        ("sensor", "Detection", "PROOF_MISMATCH TEMP_DEVIATION"),
        ("sensor", "Alarm status", "SEVERITY ACK_STATE COMMISSIONING_STATE"),
    ],
}


def _text(x, y, value, size=14, color="#c3cfdb"):
    return (
        f'<text x="{x}" y="{y}" text-anchor="middle" fill="{color}" '
        f'font-family="system-ui,sans-serif" font-size="{size}">{escape(value)}</text>'
    )


def _symbol(kind, x, y):
    return (
        f'<g transform="translate({x} {y})" stroke="#d4e2ed" stroke-width="2.4" '
        f'fill="#101922" stroke-linejoin="round">{SYMBOLS[kind]}</g>'
    )


def _line(path, color):
    return f'<path d="{path}" fill="none" stroke="{color}" stroke-width="4"/>'


def process_card(record, template):
    """Build the image from trusted geometry and overlay native HA state labels."""
    points = {p["tag"]: p for p in template["points"]}
    body = ['<rect width="800" height="400" rx="12" fill="#0a1017"/>']
    body.append(_text(400, 33, template["name"], 20, "#e8eef4"))
    elements = []

    def reading(tag, x, y, label=None):
        body.append(_text(x, y, label or points[tag]["label"], 13))
        entity = record["bindings"].get(tag, {}).get("entity_id")
        if not entity:
            body.append(_text(x, y + 21, "Unmapped", 15, "#8494a5"))
            return
        elements.append(
            {
                "type": "state-label",
                "entity": entity,
                "title": label or points[tag]["label"],
                "style": {
                    "left": f"{x / 8}%",
                    "top": f"{(y + 16) / 4}%",
                    "color": "#e8eef4",
                    "font-weight": "600",
                    "font-size": "clamp(10px, 1.7vw, 17px)",
                    "pointer-events": "none",
                },
                **{
                    key: {"action": "none"}
                    for key in ("tap_action", "hold_action", "double_tap_action")
                },
            }
        )

    family = template["family"]
    if family == "heat_exchanger":
        steam = template["id"] == "hx_steam"
        body.extend(
            [
                _line("M32 150H305V174H360M360 215H305V262H32", "#fbbf24"),
                _line("M440 174H478V125H764", "#fb923c"),
                _line("M764 260H650V218H515V260H478V215H440M650 260V308H515V260", "#38bdf8"),
                _symbol("coil", 400, 195),
                _line("M360 174L377 184M360 215L377 206", "#fbbf24"),
                _line("M423 184L440 174M423 206L440 215", "#fb923c"),
                _symbol("valve", 165, 150),
                _symbol("pump", 582, 218),
                _symbol("pump", 582, 308),
                _text(92, 133, "Steam inlet" if steam else "Primary inlet"),
                _text(98, 290, "Condensate return" if steam else "Primary return"),
                _text(400, 244, "Heat exchanger"),
                _text(723, 246, "From load"),
            ]
        )
        if steam:
            body.extend([_symbol("sensor", 165, 262), _text(165, 325, "Steam trap")])
        reading("VALVE_CMD", 100, 66, "Valve command")
        reading("VALVE_FB", 233, 66, "Valve position")
        reading("SWT", 704, 70, "Supply to load")
        reading("RWT", 713, 295, "Return temperature")
        reading("PUMP_A_PROOF", 585, 148, "Pump A · proof")
        reading("PUMP_B_PROOF", 582, 349, "Pump B · proof")
    else:
        if family == "hydronic_pump_group":
            stations = [
                ("pump", f"Pump {n}", f"P{n}_PROOF P{n}_AMPS P{n}_FAULT")
                for n in (1, 2, 3)
                if f"P{n}_PROOF" in points
            ]
            stations.append(("sensor", "Header", "PRESSURE SPEED_FB"))
        else:
            stations = FAMILIES[family]
        if family == "hydronic_pump_group":
            for i in range(len(stations) - 1):
                x = round((i + 0.5) * 800 / len(stations))
                body.append(_line(f"M{x} 78v64", "#38bdf8"))
            first = round(400 / len(stations))
            last = round((len(stations) - 1.5) * 800 / len(stations))
            body.append(_line(f"M25 78H{last}M{first} 142H780", "#38bdf8"))
        elif family == "air_handling_unit":
            body.append(_line("M30 98H770M30 122H770", "#64748b"))
        elif family != "alarm_fdd":
            body.append(_line("M30 110H770", "#64748b"))
        for i, (kind, heading, tags) in enumerate(stations):
            x = round((i + 0.5) * 800 / len(stations))
            # Separate monitoring stations also suit electrical and FDD templates.
            body.extend([_symbol(kind, x, 110), _text(x, 160, heading, 18, "#e8eef4")])
            for j, tag in enumerate(tag for tag in tags.split() if tag in points):
                reading(tag, x, 205 + j * 62)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400">' + "".join(body) + "</svg>"
    )
    return {
        "type": "picture-elements",
        "title": record["name"],
        "elements": elements,
        "image": "data:image/svg+xml;base64," + b64encode(svg.encode()).decode(),
    }
