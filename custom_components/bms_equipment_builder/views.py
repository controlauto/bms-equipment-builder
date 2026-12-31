"""Monitoring dashboards: per-equipment P&ID views and multi-equipment system views.

Generated views are read-only. They use native cards (picture-elements, history-graph, entities
with plain rows, markdown) plus the integration's own drawing cards (see ``isometric``), and never
carry service calls, toggles, setpoint writes or JavaScript. Taps open the more-info dialog only
for sensors and binary sensors; everything else has no tap action.

An existing drawing of the same equipment is reused only from a local file of this Home
Assistant (``/local/...``). A live value is placed on that drawing only where an existing view
already binds one of the drawing's elements to exactly the entity of the point (verified).
Elements bound to several entities are offered for administrator review (candidate) and placed
only once accepted. Anything else stays off the drawing and is listed under it.
"""

from __future__ import annotations

import base64
from html import escape
import copy
import re
import xml.etree.ElementTree as ET

from . import art, isometric, pid

READ_DOMAINS = ("sensor.", "binary_sensor.")
LABEL_STYLE = {
    "color": "#e8eef4",
    # Scales with the drawing so the longest state ("Not running", "Unavailable") stays inside
    # its value box from phone to wide desktop.
    "font-size": "clamp(6px, 1.25vw, 19px)",
    "font-weight": "700",
    "white-space": "nowrap",
    "pointer-events": "auto",
}
NO_ACTIONS = {"hold_action": {"action": "none"}, "double_tap_action": {"action": "none"}}
SVG_NS = "http://www.w3.org/2000/svg"
MAX_DRAWING_BYTES = 2_000_000


def tap(entity_id):
    """more-info for read-only domains, nothing for anything that could be operated."""
    if entity_id and entity_id.startswith(READ_DOMAINS):
        return {"tap_action": {"action": "more-info"}, **NO_ACTIONS}
    return {"tap_action": {"action": "none"}, **NO_ACTIONS}


def data_uri(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _pct(value, total):
    return f"{100 * value / total:.2f}%"


def _label(entity_id, x, y, width, height, anchor="start"):
    shift = {"start": "0", "middle": "-50%", "end": "-100%"}[anchor]
    return {
        "type": "state-label",
        "entity": entity_id,
        "style": {
            **LABEL_STYLE,
            "left": _pct(x, width),
            "top": _pct(y, height),
            "transform": f"translate({shift}, -50%)",
        },
        **tap(entity_id),
    }


def _status_icon(entity_id, x, y, width, height, icon, color, title):
    """Icon shown only while the entity is on (run proof, fault)."""
    return {
        "type": "conditional",
        "conditions": [{"condition": "state", "entity": entity_id, "state": "on"}],
        "elements": [
            {
                "type": "icon",
                "icon": icon,
                "title": title,
                "style": {
                    "left": _pct(x, width),
                    "top": _pct(y, height),
                    "color": color,
                    "--mdc-icon-size": "clamp(12px, 2vw, 26px)",
                },
                **tap(None),
            }
        ],
    }


def _symbol_look(sym, state, entity, title, width, height):
    """The symbol redrawn in its run or fault look, shown only while the entity is on."""
    look = art.symbol_overlay(sym["kind"], state, sym.get("scale", 1.0), sym.get("mirror", False))
    cx = sym["x"] + look["x0"] + look["w"] / 2
    cy = sym["y"] + look["y0"] + look["h"] / 2
    return {
        "type": "conditional",
        "conditions": [{"condition": "state", "entity": entity, "state": "on"}],
        "elements": [
            {
                "type": "image",
                "image": look["image"],
                "title": title,
                "style": {
                    "left": _pct(cx, width),
                    "top": _pct(cy, height),
                    "width": _pct(look["w"], width),
                    "transform": "translate(-50%, -50%)",
                    "pointer-events": "none",
                },
                **tap(None),
            }
        ],
    }


# Moving dashes drawn over a pipe or duct while its medium flows: (colour, width, dash, gap).
FLOW_LOOK = {
    "water": ("#a9d6f5", 3, 10, 14),
    "hot_water": ("#f4b39f", 3, 10, 14),
    "chilled_water": ("#a6e0fb", 3, 10, 14),
    "condenser_water": ("#9fe3c9", 3, 10, 14),
    "steam": ("#f5d29a", 3, 6, 10),
    "condensate": ("#c2ccd6", 2, 6, 12),
    "primary": ("#c2ccd6", 3, 10, 14),
    "air": ("#9fb3c6", 6, 18, 30),
}


def flow_svg(paths, width, height, occluders=()):
    """Transparent layer, same size as the drawing, with dashes moving along each path.

    Paths are drawn in flow direction, so a decreasing dash offset moves the dashes downstream.
    ``occluders`` are symbol areas (valves, coils, fans...) the flow passes behind.
    Plain CSS animation inside the SVG: no script, works in an <img>.
    """
    parts = []
    for d, medium in paths:
        color, w, dash, gap = FLOW_LOOK.get(medium, FLOW_LOOK["water"])
        period = dash + gap
        parts.append(
            f'<path d="{escape(d)}" fill="none" stroke="{color}" stroke-width="{w}" '
            f'stroke-linecap="round" stroke-dasharray="{dash} {gap}" '
            f'style="animation:f{period} {period / 24:.2f}s linear infinite"/>'
        )
    periods = sorted({sum(FLOW_LOOK.get(m, FLOW_LOOK["water"])[2:]) for _d, m in paths})
    css = "".join(
        f"@keyframes f{p}{{from{{stroke-dashoffset:0}}to{{stroke-dashoffset:-{p}}}}}"
        for p in periods
    )
    mask, body = "", "".join(parts)
    if occluders:
        holes = "".join(
            f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}" '
            f'fill="#000"/>'
            for x0, y0, x1, y1 in occluders
        )
        mask = (
            f'<mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="{width}" '
            f'height="{height}"><rect width="{width}" height="{height}" fill="#fff"/>{holes}</mask>'
        )
        body = f'<g mask="url(#m)">{body}</g>'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}"><style>{css}</style>{mask}{body}</svg>'
    )


def flow_conditions(flow, bindings):
    """Conditions that show a flow layer: a mapped run proof on (any of them), else the first
    mapped opening point above zero. None when nothing that proves flow is mapped."""
    proofs = [bindings[t] for t in flow.get("proofs", []) if bindings.get(t)]
    if proofs:
        conds = [{"condition": "state", "entity": e, "state": "on"} for e in proofs]
        return conds if len(conds) == 1 else [{"condition": "or", "conditions": conds}]
    for tag in flow.get("open", []):
        if bindings.get(tag):
            return [{"condition": "numeric_state", "entity": bindings[tag], "above": 0.5}]
    return None


def flow_elements(drawing, bindings):
    """One conditional full-size layer per flow group whose condition is mapped."""
    w, h = drawing["width"], drawing["height"]
    out = []
    for flow in (drawing.get("flows") or {}).values():
        conditions = flow_conditions(flow, bindings)
        if not conditions:
            continue
        out.append(
            {
                "type": "conditional",
                "conditions": conditions,
                "elements": [
                    {
                        "type": "image",
                        "image": data_uri(
                            flow_svg(flow["paths"], w, h, drawing.get("occluders") or ())
                        ),
                        "style": {
                            "left": "50%",
                            "top": "50%",
                            "width": "100%",
                            "transform": "translate(-50%, -50%)",
                            "pointer-events": "none",
                        },
                        **tap(None),
                    }
                ],
            }
        )
    return out


# ---- generated live looks of dampers, valves, coils and safety instruments ----------------


def _num(entity, above=None, below=None):
    cond = {"condition": "numeric_state", "entity": entity}
    if above is not None:
        cond["above"] = above
    if below is not None:
        cond["below"] = below
    return cond


def _look(svg, x, y, w, h, width, height, conditions, title):
    """A small image centred on (x, y) of the drawing, shown while ``conditions`` hold."""
    return {
        "type": "conditional",
        "conditions": conditions,
        "elements": [
            {
                "type": "image",
                "image": data_uri(svg),
                "title": title,
                "style": {
                    "left": _pct(x, width),
                    "top": _pct(y, height),
                    "width": _pct(w, width),
                    "transform": "translate(-50%, -50%)",
                    "pointer-events": "none",
                },
                **tap(None),
            }
        ],
    }


def _svg(w, h, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">{body}</svg>'
    )


def damper_svg(angle, color, vertical):
    """Damper frame with its three blades turned ``angle`` degrees from closed."""
    blades = ""
    for d in (-12, 0, 12):
        if vertical:  # vertical duct: closed blades are horizontal
            cx, cy, line = 22, 24 + d, f"M7 {24 + d} H37"
        else:  # horizontal duct: closed blades are vertical
            cx, cy, line = 22 + d, 24, f"M{22 + d} 9 V39"
        blades += (
            f'<path d="{line}" stroke="{color}" stroke-width="3.2" stroke-linecap="round" '
            f'transform="rotate({angle} {cx} {cy})"/>'
        )
    return _svg(
        44,
        48,
        f'<rect x="1" y="1" width="42" height="46" rx="3" fill="#0f1a24" stroke="{color}" '
        f'stroke-width="2"/>{blades}',
    )


def valve_svg(color, vertical):
    body = "M2 0 L30 0 L2 32 L30 32 Z" if vertical else "M0 2 L0 30 L32 2 L32 30 Z"
    return _svg(
        32,
        32,
        f'<path d="{body}" fill="{color}" fill-opacity=".85" stroke="#e8eef4" '
        f'stroke-width="1.5" stroke-linejoin="round"/>',
    )


def coil_svg(kind):
    color = {"heat": "#f87171", "cool": "#38bdf8", "steam": "#fbbf24"}.get(kind, "#fbbf24")
    zig = " ".join(f"L{16 + (8 if i % 2 else -8)} {4 + i * 7}" for i in range(9))
    return _svg(
        32,
        64,
        f'<rect x="1" y="1" width="30" height="62" rx="3" fill="{color}" fill-opacity=".25" '
        f'stroke="{color}" stroke-width="2"><animate attributeName="fill-opacity" '
        f'values=".12;.45;.12" dur="2s" repeatCount="indefinite"/></rect>'
        f'<path d="M16 1 {zig}" fill="none" stroke="{color}" stroke-width="2.2"/>',
    )


def trip_svg():
    return _svg(
        76,
        76,
        '<circle cx="38" cy="38" r="26" fill="#7f1d1d" fill-opacity=".35" stroke="#f87171" '
        'stroke-width="4"><animate attributeName="r" values="24;34;24" dur="1s" '
        'repeatCount="indefinite"/><animate attributeName="stroke-opacity" values="1;.2;1" '
        'dur="1s" repeatCount="indefinite"/></circle>',
    )


def dynamic_elements(drawing, bindings):
    """Generated looks that follow live values:

    * dampers: blades half open (10-60 %) or open (60 % and above), from the position point;
    * valves: amber while modulating (1-95 %), green when fully open (95 % and above);
    * coils: glow while their valve is open (above 1 %);
    * safety instruments: a pulsing red ring while the trip is on.
    """
    w, h = drawing["width"], drawing["height"]
    out = []
    for dyn in drawing.get("dynamics") or []:
        entity = next((bindings[t] for t in dyn["tags"] if bindings.get(t)), None)
        if not entity:
            continue
        x, y, kind = dyn["x"], dyn["y"], dyn["kind"]
        if kind == "damper":
            v = dyn.get("vertical", False)
            out.append(
                _look(
                    damper_svg(45, "#fbbf24", v),
                    x,
                    y,
                    44,
                    48,
                    w,
                    h,
                    [_num(entity, above=10, below=60)],
                    "Damper partly open",
                )
            )
            out.append(
                _look(
                    damper_svg(80, "#34d399", v),
                    x,
                    y,
                    44,
                    48,
                    w,
                    h,
                    [_num(entity, above=59.9)],
                    "Damper open",
                )
            )
        elif kind == "valve":
            v = dyn.get("vertical", False)
            out.append(
                _look(
                    valve_svg("#f59e0b", v),
                    x,
                    y,
                    32,
                    32,
                    w,
                    h,
                    [_num(entity, above=1, below=95)],
                    "Valve modulating",
                )
            )
            out.append(
                _look(
                    valve_svg("#34d399", v),
                    x,
                    y,
                    32,
                    32,
                    w,
                    h,
                    [_num(entity, above=94.9)],
                    "Valve open",
                )
            )
        elif kind == "coil":
            out.append(
                _look(
                    coil_svg(dyn.get("coil")),
                    x,
                    y,
                    32,
                    64,
                    w,
                    h,
                    [_num(entity, above=1)],
                    "Coil active",
                )
            )
        elif kind == "trip":
            out.append(
                _look(
                    trip_svg(),
                    x,
                    y,
                    76,
                    76,
                    w,
                    h,
                    [{"condition": "state", "entity": entity, "state": "on"}],
                    "Trip",
                )
            )
    return out


# Value labels per screen: (media query, width taken by the sidebar and margins). The font
# follows the card width (1.25 % of it for a 1200-unit drawing) so the longest state stays in
# its value box. Phones get no labels on the drawing: the tiles under it show every value.
LABEL_SCREENS = (
    ("(min-width: 870px)", "272px"),
    ("(min-width: 700px) and (max-width: 869px)", "16px"),
)


def label_font(gutter, width=pid.W):
    k = 1.25 * pid.W / width / 100
    return f"clamp(6px, calc((100vw - {gutter}) * {k:.5f}), 19px)"


def screen_labels(labels, width=pid.W):
    """The same value labels once per screen range, each with its own font size."""
    return [
        {
            "type": "conditional",
            "conditions": [{"condition": "screen", "media_query": query}],
            "elements": [
                {**lab, "style": {**lab["style"], "font-size": label_font(gutter, width)}}
                for lab in labels
            ],
        }
        for query, gutter in LABEL_SCREENS
        if labels
    ]


def overlay(drawing, bindings):
    """picture-elements elements for a drawing: state labels on anchors and status icons."""
    w, h = drawing["width"], drawing["height"]
    elements = flow_elements(drawing, bindings)  # under the values and status looks
    elements += dynamic_elements(drawing, bindings)
    labels = []
    for tag, a in drawing["anchors"].items():
        entity = bindings.get(tag)
        if not entity or a.get("status") in ("candidate", "unplaced"):
            continue
        labels.append(_label(entity, a["x"], a["y"], w, h, a.get("anchor", "start")))
    elements += screen_labels(labels, w)
    for sym in drawing.get("symbols", {}).values():
        proof = bindings.get(sym.get("proof") or "")
        fault = bindings.get(sym.get("fault") or "")
        looks = [(proof, "run", "Run proof on"), (fault, "fault", "Fault")]
        for entity, state, title in looks:
            if not entity:  # running only from a mapped run proof, never from a command
                continue
            if sym.get("kind") in art.BOXES:
                elements.append(_symbol_look(sym, state, entity, title, w, h))
            else:
                icon, color, dx = (
                    ("mdi:check-circle", "#34d399", 26)
                    if state == "run"
                    else ("mdi:alert-circle", "#f87171", -26)
                )
                elements.append(
                    _status_icon(entity, sym["x"] + dx, sym["y"] - 26, w, h, icon, color, title)
                )
    return elements


def bindings_of(record, template):
    tags = {p["tag"] for p in template["points"]}
    return {
        tag: b["entity_id"]
        for tag, b in record.get("bindings", {}).items()
        if tag in tags and b.get("entity_id")
    }


def equipment_cards(record, template, drawing, source=None, sections=None, skip=(), info=None):
    """Cards of one equipment view: header, drawing, then one compact tile per mapped point
    (analog points carry a small trend line)."""
    bindings = bindings_of(record, template)
    header = [f"## {record['name']}", f"{template['name']}"]
    if record.get("location"):
        header[-1] += f" · {record['location']}"
    header[-1] += " · monitoring only"
    if source:
        header.append(
            f"Drawing reused from the existing view **{source['title']}** · "
            f"[Open original view]({source['link']})"
        )
    cards = [
        {"type": "markdown", "content": "\n\n".join(header)},
        {
            "type": "picture-elements",
            "image": drawing["image"],
            "elements": overlay(drawing, bindings),
        },
    ]
    tiles, off_drawing = [], []
    for p in template["points"]:
        entity = bindings.get(p["tag"])
        if not entity:  # unmapped points are hidden; the Configuration page lists them
            continue
        if entity in skip:  # already shown in Operator controls on the same page
            continue
        short = drawing["anchors"].get(p["tag"], {}).get("label")
        tiles.append(point_tile(p, entity, short, info))
        status = drawing["anchors"].get(p["tag"], {}).get("status")
        if status in ("candidate", "unplaced"):
            off_drawing.append(p["label"])
    if tiles:
        cards.extend(tile_grids(tiles, (4, 3, 2)))
    sections = sections or {}
    if sections.get("alarms"):  # shown only while at least one condition is active
        cards.append(
            {
                "type": "entity-filter",
                "entities": [{"entity": e, "name": label} for e, label in sections["alarms"]],
                "conditions": [{"condition": "state", "state": "on"}],
                "card": {"type": "entities", "title": "Active alarms", "state_color": True},
                "show_empty": False,
            }
        )
    cards += _section(
        "Status",
        [entity_tile(e, label) for e, label in sections.get("status", [])],
        (4, 3, 2),
        icon="mdi:information-outline",
    )
    cards += _section(
        "More process values",
        [
            entity_tile(e, label, trend=_numeric(e, info))
            for e, label in sections.get("process", [])
        ],
        (4, 3, 2),
        icon="mdi:gauge",
    )
    notes = []
    if off_drawing:
        notes.append(
            "**Not placed on the drawing** (association not verified): " + ", ".join(off_drawing)
        )
    if notes:
        cards.append({"type": "markdown", "content": "\n\n".join(notes)})
    return cards


NUMERIC_DOMAINS = ("sensor.", "number.", "input_number.")
WRITE_FEATURES = {
    "number.": {"type": "numeric-input", "style": "buttons"},
    "input_number.": {"type": "numeric-input", "style": "buttons"},
    "switch.": {"type": "toggle"},
    "input_boolean.": {"type": "toggle"},
    "select.": {"type": "select-options"},
    "input_select.": {"type": "select-options"},
}
PROTECTED_ROLES = ("safety_feedback", "safety", "interlock")


# Viewport ranges for (desktop, tablet, phone) layouts.
SCREENS = (
    "(min-width: 1280px)",
    "(min-width: 700px) and (max-width: 1279px)",
    "(max-width: 699px)",
)


def filled_grid(cards, columns):
    """Rows of ``columns`` cards with no empty cells: full rows in one grid, the last partial
    row in its own grid whose cards share the whole width."""
    columns = max(1, min(columns, len(cards)))
    full = len(cards) - len(cards) % columns
    grids = []
    if full:
        grids.append({"type": "grid", "columns": columns, "square": False, "cards": cards[:full]})
    if full < len(cards):
        rest = cards[full:]
        grids.append({"type": "grid", "columns": len(rest), "square": False, "cards": rest})
    return grids[0] if len(grids) == 1 else {"type": "vertical-stack", "cards": grids}


def responsive_grid(cards, columns):
    """The same cards for (desktop, tablet, phone), each layout filling every row."""
    return [
        {
            "type": "conditional",
            "conditions": [{"condition": "screen", "media_query": query}],
            "card": filled_grid(cards, cols),
        }
        for query, cols in zip(SCREENS, columns, strict=True)
    ]


def _has_graph(tile):
    return any(f.get("type") == "trend-graph" for f in tile.get("features", []))


def tile_grids(tiles, columns):
    """Tiles with a trend line and tiles without one in separate rows, so every row has one
    height and no tile carries empty space."""
    graphs = [t for t in tiles if _has_graph(t)]
    plain = [t for t in tiles if not _has_graph(t)]
    return (responsive_grid(graphs, columns) if graphs else []) + (
        responsive_grid(plain, columns) if plain else []
    )


def short_label(point, label=None):
    """The drawing's short label of a point (\"Supply temp\"), else its template label."""
    return label or point["label"]


def _numeric(entity, info):
    """A sensor Home Assistant can draw a trend line for: it reports a unit (when known)."""
    if not entity.startswith("sensor."):
        return False
    return info is None or bool((info.get(entity) or {}).get("unit"))


def point_tile(point, entity, label=None, info=None):
    """Read-only tile of one point; analog points get a 12 h trend line."""
    tile = {
        "type": "tile",
        "entity": entity,
        "name": short_label(point, label),
        "state_content": "state",
        **tap(entity),
        "icon_tap_action": {"action": "none"},
    }
    # Home Assistant draws trend lines for sensors only; other tiles would keep an empty band.
    if point["data_type"] == "analog" and _numeric(entity, info):
        tile["features"] = [{"type": "trend-graph", "hours_to_show": 12}]
        tile["features_position"] = "bottom"
    return tile


def _write_feature(entity):
    return next((f for d, f in WRITE_FEATURES.items() if entity.startswith(d)), None)


def entity_tile(eid, label, writable=False, trend=False):
    """Tile of one entity: a control when ``writable`` (numeric box, toggle or select), else read
    only; ``trend`` adds a 12 h trend line to numeric sensors."""
    tile = {"type": "tile", "entity": eid, "name": label, "state_content": "state"}
    feature = _write_feature(eid) if writable else None
    if feature:
        tile.update(
            {
                "features": [feature],
                "features_position": "bottom",
                "tap_action": {"action": "more-info"},
            }
        )
        return tile
    tile.update({**tap(eid), "icon_tap_action": {"action": "none"}})
    if trend and eid.startswith("sensor."):
        tile.update(
            {
                "features": [{"type": "trend-graph", "hours_to_show": 12}],
                "features_position": "bottom",
            }
        )
    return tile


def _section(title, tiles, columns=(3, 2, 1), icon=None):
    if not tiles:
        return []
    heading = {"type": "heading", "heading": title, "heading_style": "subtitle"}
    if icon:
        heading["icon"] = icon
    return [heading, *tile_grids(tiles, columns)]


def _mode_text(locked, operable):
    if locked:
        return (
            "🔒 **Locked**: this equipment is listed as locked in the integration "
            "options (for example commissioning pending). Values are shown read only."
        )
    if not operable:
        return (
            "Read only: the integration option *Operable controls in generated dashboards* is "
            "off, so values are shown as they are now and nothing can be changed here."
        )
    return (
        "Changes are written to Home Assistant at once. Safety and interlock "
        "points, limits, trips and alarm thresholds are never operable here."
    )


def _tiles(items, writable):
    return [entity_tile(e, label, writable) for e, label in items]


def control_cards(record, template, drawing, writable, sections=None):
    """Template setpoints and commands plus the operator controls of the curated entities."""
    bindings = bindings_of(record, template)
    groups = {"setpoint": [], "command": []}
    for p in template["points"]:
        entity = bindings.get(p["tag"])
        if not entity or p["role"] in PROTECTED_ROLES or p["role"] not in groups:
            continue
        name = short_label(p, drawing["anchors"].get(p["tag"], {}).get("label"))
        groups[p["role"]].append(entity_tile(entity, name, writable))
    sections = sections or {}
    return (
        _section("Setpoints", groups["setpoint"], icon="mdi:target")
        + _section("Commands", groups["command"], icon="mdi:gesture-tap")
        + _section(
            "Modes & manual",
            _tiles(sections.get("controls", []), writable),
            icon="mdi:tune-vertical",
        )
    )


def engineering_cards(record, template, writable, sections=None):
    """Engineering setting groups, protected settings (read only) and sensor diagnostics."""
    sections = sections or {}
    cards = []
    for group, items in (sections.get("settings") or {}).items():
        cards += _section(group, _tiles(items, writable), icon="mdi:cog-outline")
    cards += _section(
        "Protected settings · read only",
        _tiles(sections.get("protected", []), False),
        icon="mdi:shield-lock",
    )
    cards += _section(
        "Sensor diagnostics", _tiles(sections.get("diagnostics", []), False), icon="mdi:stethoscope"
    )
    protected = [
        p["label"]
        for p in template["points"]
        if p["role"] in PROTECTED_ROLES and bindings_of(record, template).get(p["tag"])
    ]
    if protected:
        cards.append(
            {
                "type": "markdown",
                "content": "🛡️ **Protected points (never operable)**: " + ", ".join(protected),
            }
        )
    return cards


def settings_cards(record, template, drawing, locked=False, sections=None, operable=True):
    """Header, drawing, controls and engineering settings (see control_cards and
    engineering_cards). Controls appear only when ``operable`` and not ``locked``."""
    writable = operable and not locked
    header = [
        f"## {record['name']} · Settings",
        f"{template['name']}",
        _mode_text(locked, operable),
    ]
    return [
        {"type": "markdown", "content": "\n\n".join(header)},
        {
            "type": "picture-elements",
            "image": drawing["image"],
            "elements": overlay(drawing, bindings_of(record, template)),
        },
        *control_cards(record, template, drawing, writable, sections),
        *engineering_cards(record, template, writable, sections),
    ]


def settings_view(record, template, drawing, locked=False, sections=None, operable=True):
    return {
        "title": "Settings",
        "path": "settings",
        "type": "panel",
        "icon": "mdi:tune-variant",
        "cards": [
            {
                "type": "vertical-stack",
                "cards": settings_cards(record, template, drawing, locked, sections, operable),
            }
        ],
    }


def active_alarms(sections, title="Active alarms"):
    """Entity filter that shows the alarm conditions that are on, and nothing otherwise."""
    if not sections.get("alarms"):
        return []
    return [
        {
            "type": "entity-filter",
            "entities": [{"entity": e, "name": label} for e, label in sections["alarms"]],
            "conditions": [{"condition": "state", "state": "on"}],
            "card": {"type": "entities", "title": title, "state_color": True},
            "show_empty": False,
        }
    ]


def alarm_cards(record, sections, operable=False):
    """All alarm conditions, (operable only) the equipment's action buttons, 72 h history."""
    alarms = sections.get("alarms", [])
    watched = [e for e, _ in alarms] + [e for e, _ in sections.get("status", [])]
    cards = []
    cards += _section(
        "All conditions",
        [entity_tile(e, label) for e, label in alarms],
        (4, 3, 2),
        icon="mdi:alarm-light-outline",
    )
    if operable and sections.get("actions"):
        resets = [
            {
                "type": "tile",
                "entity": e,
                "name": label,
                "tap_action": {
                    "action": "perform-action",
                    "perform_action": "button.press",
                    "target": {"entity_id": e},
                    "confirmation": {"text": f"{label}: press now?"},
                },
                "icon_tap_action": {"action": "none"},
            }
            for e, label in sections["actions"]
        ]
        cards += _section("Actions", resets, icon="mdi:gesture-tap-button")
    # A compact timeline (one row per condition) instead of a fixed-height logbook box.
    timeline = [e for e in watched if e.startswith("binary_sensor.")]
    for i in range(0, len(timeline), 10):
        cards.append(
            {
                "type": "history-graph",
                "title": "Alarm history · 72 h" if i == 0 else None,
                "hours_to_show": 72,
                "entities": timeline[i : i + 10],
            }
        )
    for card in cards:
        if card.get("title", "") is None:
            del card["title"]
    return cards


def alarms_view(record, sections, operable=False):
    """Alarm conditions, the ones active now, their 72 h history and (operable only) resets."""
    cards = [
        {
            "type": "markdown",
            "content": f"## {record['name']} · Alarms\n\nActive conditions are listed first; the "
            "history shows every change of these conditions and of the equipment status.",
        },
        *active_alarms(sections, "Active now"),
        *alarm_cards(record, sections, operable),
    ]
    return {
        "title": "Alarms",
        "path": "alarms",
        "type": "panel",
        "icon": "mdi:alarm-light",
        "cards": [{"type": "vertical-stack", "cards": cards}],
    }


def grafana_link(record, grafana_panel):
    uid = "bms-" + record["id"].replace("_", "-")
    return f"📈 [Open Grafana](/{grafana_panel}) · long-term trends in dashboard `{uid}`"


def trend_graphs(record, template, sections, info):
    """24 h history graphs grouped by unit, then run and command states."""
    from .extras import trend_groups

    bound = list(bindings_of(record, template).values())
    numeric = bound + [e for e, _ in sections.get("process", [])]
    cards = []
    for title, entities in trend_groups(numeric, info):
        cards.append(
            {"type": "history-graph", "title": title, "hours_to_show": 24, "entities": entities}
        )
    runs = [
        e
        for e in bound + [e for e, _ in sections.get("status", [])]
        if e.startswith("binary_sensor.")
    ]
    if runs:
        cards.append(
            {
                "type": "history-graph",
                "title": "Run and command states",
                "hours_to_show": 24,
                "entities": list(dict.fromkeys(runs))[:8],
            }
        )
    return cards


def trends_view(record, template, sections, info, grafana_panel=None):
    """24 h trends grouped by unit, run states, and a link to Grafana when configured."""
    head = f"## {record['name']} · Trends\n\nLast 24 hours, grouped by unit."
    if grafana_panel:
        head += "\n\n" + grafana_link(record, grafana_panel)
    cards = [{"type": "markdown", "content": head}, *trend_graphs(record, template, sections, info)]
    return {
        "title": "Trends",
        "path": "trends",
        "type": "panel",
        "icon": "mdi:chart-line",
        "cards": [{"type": "vertical-stack", "cards": cards}],
    }


def _md(value):
    return str(value if value not in (None, "") else "—").replace("|", "\\|").replace("\n", " ")


def configuration_view(record, template):
    """Engineering configuration of the equipment: identity, point map, checklist, sequence."""
    return {
        "title": "Configuration",
        "path": "configuration",
        "icon": "mdi:cog",
        "type": "panel",
        "cards": [{"type": "vertical-stack", "cards": configuration_cards(record, template)}],
    }


def configuration_cards(record, template):
    """Identity, notes, the full point map (mapped or not), checklist and sequence."""
    bindings = record.get("bindings", {})
    controller = record.get("controller") or {}
    ctl = " · ".join(str(v) for v in (controller.get("reference"), controller.get("model")) if v)
    info = [  # one wide row: the table spans the card instead of leaving half of it empty
        "| Equipment | Template | Location | Lifecycle | Protocol | Controller | Revision |",
        "|---|---|---|---|---|---|---|",
        f"| **{_md(record['name'])}** `{record['id']}` | {_md(template['name'])} | "
        f"{_md(record.get('location'))} | {_md(record.get('lifecycle'))} | "
        f"{_md(record.get('protocol'))} | {_md(ctl)} | {_md(record.get('revision'))} · "
        f"{_md(str(record.get('updated') or '')[:16].replace('T', ' '))} |",
    ]
    if record.get("notes"):
        info.append("\n" + _md(record["notes"]))
    rows = [
        "| Tag | Point | Role | Unit | Entity | Unit ✓ | Live |",
        "|---|---|---|---|---|---|---|",
    ]
    mapped = 0
    na = record.get("not_applicable") or {}
    for p in template["points"]:
        if p["tag"] in na:
            rows.append(
                f"| `{p['tag']}` | {_md(p['label'])} | {p['role']} | "
                f"{_md(p['engineering_unit'])} | *n/a: {_md(na[p['tag']])}* | — | — |"
            )
            continue
        b = bindings.get(p["tag"]) or {}
        eid = b.get("entity_id")
        mapped += bool(eid)
        live = (
            "{{ states('"
            + eid
            + "') }} {{ state_attr('"
            + eid
            + "', 'unit_of_measurement') or '' }}"
            if eid
            else "—"
        )
        lock = " 🛡️" if p["role"] in PROTECTED_ROLES else ""
        rows.append(
            f"| `{p['tag']}` | {_md(p['label'])}{lock} | {p['role']} | "
            f"{_md(p['engineering_unit'])} | {('`' + eid + '`') if eid else '*unmapped*'} | "
            f"{'✓' if b.get('unit_verified') else '—'} | {live} |"
        )
    checks = record.get("checks") or {}
    tests = ["| Test | Description | Result | Evidence |", "|---|---|---|---|"]
    for t in template["tests"]:
        c = checks.get(t["id"]) or {}
        tests.append(
            f"| {t['id']} | {_md(t['description'])} | {_md(c.get('result') or 'pending')} | "
            f"{_md((c.get('evidence') or '')[:160])} |"
        )
    cards = [
        {"type": "markdown", "content": "## Equipment\n" + "\n".join(info)},
        {
            "type": "markdown",
            "content": f"## Point map · {mapped}/{len(template['points']) - len(na)} mapped"
            + (f" · {len(na)} n/a" if na else "")
            + "\n"
            + "\n".join(rows),
        },
        {"type": "markdown", "content": "## Commissioning checklist\n" + "\n".join(tests)},
        {
            "type": "markdown",
            "content": "## Sequence of operation (reference)\n" + template["sequence"],
        },
    ]
    return cards


def generic_drawing(record, template):
    drawing = pid.render(record, template)
    for a in drawing["anchors"].values():
        a["status"] = "template" if a.get("entity_id") else "unmapped"
    drawing["image"] = data_uri(drawing["svg"])
    return drawing


def _layout_cards(card):
    return (
        card["cards"] if card["type"] == "grid" else [c for g in card["cards"] for c in g["cards"]]
    )


def _title(text, icon):
    return {"type": "heading", "heading": text, "heading_style": "title", "icon": icon}


def machine_view(
    record,
    template,
    drawing,
    source=None,
    sections=None,
    info=None,
    operable=False,
    locked=False,
    grafana_panel=None,
    style="native",
    system=None,
    overrides=None,
    pid_views="both",
):
    """The whole machine on one page, in the order operators read it: drawing, active alarms,
    operator controls, process & pumps, 24 h trends, engineering adjustments, alarms and
    configuration. Controls are operable only with the option on and the machine not locked."""
    from . import page

    sections = sections or {}
    info = info or {}
    writable = operable and not locked
    bindings = bindings_of(record, template)
    model = page.page_model(record, template, drawing, sections, info, writable, bindings)
    drawing_card = {
        "type": "picture-elements",
        "image": drawing["image"],
        "elements": overlay(drawing, bindings),
    }
    iso = isometric.card(record, template, bindings, model, sections, info, overrides)
    extra = []
    if source:
        extra.append(
            f"Drawing reused from the existing view **{source['title']}** · "
            f"[Open original view]({source['link']})"
        )
    if style == "enhanced":
        if isinstance(drawing.get("floorplan_card"), dict):
            # The machine's own floorplan card, with its live rules, exactly as its view has it.
            drawing_card = copy.deepcopy(drawing["floorplan_card"])
            if writable and overrides:
                # press and hold an output's symbol 3 s for Auto / Manual (BAS Wire Sheet)
                from . import overrides as ovr

                found = ovr.links(record, overrides, ovr.referenced(drawing_card))
                drawing_card, _placed = ovr.apply(drawing_card, found)
        cards = page.enhanced_cards(
            model,
            record,
            isometric.with_isometric(page.framed(drawing_card), iso, record, pid_views),
            grafana_panel,
            locked,
            configuration_cards(record, template),
            system,
        )
        return {
            "title": record["name"],
            "path": "overview",
            "type": "panel",
            "icon": "mdi:pipe",
            "background": page.BG,
            "cards": [{"type": "vertical-stack", "cards": cards}],
        }
    extra.append(_mode_text(locked, operable))
    if grafana_panel:
        extra.append(grafana_link(record, grafana_panel))
    if record.get("dashboard_url", "").startswith("/") and not source:
        extra.append(f"[Open the existing view]({record['dashboard_url']})")
    drawing_card = isometric.with_isometric(drawing_card, iso, record, pid_views)
    cards = page.native_cards(model, drawing_card, extra, filled_grid, responsive_grid)
    cards += [
        _title("Configuration", "mdi:clipboard-list-outline"),
        *configuration_cards(record, template),
    ]
    return {
        "title": record["name"],
        "path": "overview",
        "type": "panel",
        "icon": "mdi:pipe",
        "cards": [{"type": "vertical-stack", "cards": cards}],
    }


def isometric_of(view):
    """The isometric card a generated page holds, for the panel's preview (None without one)."""
    for card in _walk_cards(view["cards"]):
        if card.get("type") in isometric.CARDS:
            return card
    return None


def equipment_view(record, template, drawing, source=None, path=None, sections=None):
    return {
        "title": record["name"],
        "path": path or "overview",
        "type": "panel",
        "icon": "mdi:pipe",
        "cards": [
            {
                "type": "vertical-stack",
                "cards": equipment_cards(record, template, drawing, source, sections),
            }
        ],
    }


# ---- reuse of an existing local drawing -----------------------------------------------------


def _walk_cards(cards):
    for card in cards or []:
        if not isinstance(card, dict):
            continue
        yield card
        yield from _walk_cards(card.get("cards"))
        if isinstance(card.get("card"), dict):
            yield from _walk_cards([card["card"]])


def _entities_of(value):
    out = []
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict) and isinstance(item.get("entity"), str):
            out.append(item["entity"])
    return out


def view_sources(configs):
    """Drawings referenced by existing dashboards: [{link, title, image, stylesheet, links}]."""
    found = []
    for url_path, config in (configs or {}).items():
        for index, view in enumerate((config or {}).get("views") or []):
            if not isinstance(view, dict):
                continue
            cards = list(_walk_cards(view.get("cards")))
            for section in view.get("sections") or []:
                if isinstance(section, dict):
                    cards += list(_walk_cards(section.get("cards")))
            for card in cards:
                if card.get("type") != "custom:floorplan-card":
                    continue
                conf = card.get("config") if isinstance(card.get("config"), dict) else card
                image = conf.get("image")
                if isinstance(image, dict):
                    image = image.get("location")
                if not isinstance(image, str):
                    continue
                links = []
                for rule in conf.get("rules") or []:
                    if not isinstance(rule, dict):
                        continue
                    elements = rule.get("elements") or [rule.get("element")]
                    entities = _entities_of(rule.get("entities") or rule.get("entity"))
                    for element in elements:
                        if isinstance(element, str) and entities:
                            links.append({"element": element, "entities": sorted(set(entities))})
                found.append(
                    {
                        "link": f"/{url_path}/{view.get('path') or index}",
                        "title": str(view.get("title") or view.get("path") or index),
                        "image": image,
                        "stylesheet": conf.get("stylesheet")
                        if isinstance(conf.get("stylesheet"), str)
                        else None,
                        "links": links,
                        "card": copy.deepcopy(card),
                    }
                )
    return found


def match_source(sources, record, template):
    """The existing drawing that references most of this equipment's bound entities (>= 2)."""
    bound = set(bindings_of(record, template).values())
    best, best_score = None, 1
    for source in sources:
        referenced = {e for link in source["links"] for e in link["entities"]}
        score = len(bound & referenced)
        if score > best_score:
            best, best_score = source, score
    return best


def _local_path(url):
    """Relative www/ path of a /local/ URL, or None for anything else."""
    if not isinstance(url, str) or not url.startswith("/local/"):
        return None
    rel = url[len("/local/") :].split("?", 1)[0].split("#", 1)[0]
    if not rel or ".." in rel.split("/") or rel.startswith("/") or "\\" in rel:
        return None
    return rel


_UNSAFE_CSS = re.compile(r"@import|url\(\s*['\"]?(?!#)|expression\(|javascript:", re.I)
_CSS_IMPORT = re.compile(r"@import[^;]*;?", re.I)
_CSS_URL = re.compile(r"url\(\s*['\"]?(?!#)[^)]*\)", re.I)
_CSS_SCRIPT = re.compile(r"expression\(|javascript:|behavior\s*:", re.I)


def clean_css(text):
    """Stylesheet without imports, external URLs or script expressions."""
    text = _CSS_IMPORT.sub("", text or "")
    text = _CSS_URL.sub("none", text)
    return _CSS_SCRIPT.sub("blocked(", text)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def sanitize_svg(root):
    """Drop scripts, foreign objects, event handlers and external references (in place)."""
    for parent in list(root.iter()):
        for child in list(parent):
            if _local(child.tag) in ("script", "foreignObject", "iframe", "object", "embed"):
                parent.remove(child)
    for el in root.iter():
        for attr in list(el.attrib):
            name = _local(attr).lower()
            value = el.attrib[attr]
            if name.startswith("on"):
                del el.attrib[attr]
            elif name == "href" and not value.startswith("#"):
                del el.attrib[attr]
            elif name == "style" and _UNSAFE_CSS.search(value):
                del el.attrib[attr]
        if _local(el.tag) == "style" and el.text:
            el.text = clean_css(el.text)
    return root


def _transform(el, base):
    """Apply translate/scale of one element to an (ox, oy, sx, sy) frame; None if unsupported."""
    t = el.attrib.get("transform")
    if not t:
        return base
    if re.search(r"rotate|matrix|skew", t):
        return None
    ox, oy, sx, sy = base
    for m in re.finditer(r"(translate|scale)\(([^)]*)\)", t):
        nums = [float(v) for v in re.split(r"[ ,]+", m.group(2).strip()) if v]
        if m.group(1) == "translate":
            tx, ty = nums[0], nums[1] if len(nums) > 1 else 0.0
            ox, oy = ox + sx * tx, oy + sy * ty
        else:
            kx = nums[0]
            ky = nums[1] if len(nums) > 1 else kx
            sx, sy = sx * kx, sy * ky
    return ox, oy, sx, sy


def _point(el, frame):
    """One representative point of a drawing element in drawing coordinates, or None."""
    tag = _local(el.tag)
    try:
        if tag == "text":
            x, y = (
                float(el.attrib.get("x", "0").split()[0]),
                float(el.attrib.get("y", "0").split()[0]),
            )
        elif tag in ("circle", "ellipse"):
            x, y = float(el.attrib.get("cx", 0)), float(el.attrib.get("cy", 0))
        elif tag == "rect":
            x = float(el.attrib.get("x", 0)) + float(el.attrib.get("width", 0)) / 2
            y = float(el.attrib.get("y", 0)) + float(el.attrib.get("height", 0)) / 2
        elif tag == "line":
            x = (float(el.attrib.get("x1", 0)) + float(el.attrib.get("x2", 0))) / 2
            y = (float(el.attrib.get("y1", 0)) + float(el.attrib.get("y2", 0))) / 2
        else:
            return None
    except ValueError:
        return None
    ox, oy, sx, sy = frame
    return ox + sx * x, oy + sy * y


def _first_point(el, frame):
    for child in el:
        sub = _transform(child, frame)
        if sub is None:
            continue
        point = _point(child, sub) or _first_point(child, sub)
        if point:
            return point
    return None


def _locate(root):
    """{element id: (x, y, is_text, text-anchor)} for elements whose position is certain."""
    out = {}

    def visit(el, frame):
        frame = _transform(el, frame)
        if frame is None:
            return  # rotated or skewed: position not certain, never guessed
        el_id = el.attrib.get("id")
        if el_id:
            point = _point(el, frame) or _first_point(el, frame)
            if point:
                style = el.attrib.get("style", "").replace(" ", "")
                anchor = el.attrib.get("text-anchor") or next(
                    (a for a in ("middle", "end") if f"text-anchor:{a}" in style), "start"
                )
                out[el_id] = (point[0], point[1], _local(el.tag) == "text", anchor)
        for child in el:
            visit(child, frame)

    visit(root, (0.0, 0.0, 1.0, 1.0))
    return out


def reuse_drawing(source, svg_text, css_text, record, template, accepted=()):
    """Drawing dict built on an existing local SVG, or None when it cannot be used safely."""
    if not svg_text or len(svg_text) > MAX_DRAWING_BYTES:
        return None
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return None
    if _local(root.tag) != "svg":
        return None
    sanitize_svg(root)
    try:
        vb = [float(v) for v in re.split(r"[ ,]+", root.attrib["viewBox"].strip())]
        min_x, min_y, width, height = vb
    except (KeyError, ValueError):
        return None
    positions = _locate(root)
    by_entity = {}
    for link in source["links"]:
        for entity in link["entities"]:
            by_entity.setdefault(entity, []).append(link)
    bindings = bindings_of(record, template)
    anchors = {}
    blank = set()
    for p in template["points"]:
        tag = p["tag"]
        entity = bindings.get(tag)
        if not entity:
            continue
        links = [ln for ln in by_entity.get(entity, []) if ln["element"] in positions]
        exact = [ln for ln in links if ln["entities"] == [entity]]
        pool = exact or links
        if not pool:
            anchors[tag] = {"tag": tag, "label": p["label"], "status": "unplaced", "x": 0, "y": 0}
            continue
        pool.sort(key=lambda ln: (not positions[ln["element"]][2], ln["element"]))
        chosen = pool[0]["element"]
        x, y, is_text, anchor = positions[chosen]
        status = "verified" if exact else "accepted" if tag in accepted else "candidate"
        if not is_text:
            y += 34  # beside the symbol, not on it
            anchor = "middle"
        elif status in ("verified", "accepted"):
            blank.add(chosen)
        # Two points on the same element (e.g. a pump's command and proof) are stacked.
        y += 24 * sum(1 for a in anchors.values() if a.get("element") == chosen)
        anchors[tag] = {
            "tag": tag,
            "label": p["label"],
            "status": status,
            "element": chosen,
            "x": x - min_x,
            "y": y - min_y - (6 if is_text else 0),
            "anchor": anchor if anchor in ("start", "middle", "end") else "start",
        }
    if not any(a["status"] in ("verified", "candidate", "accepted") for a in anchors.values()):
        return None
    for el in root.iter():
        if el.attrib.get("id") in blank and _local(el.tag) == "text":
            for child in list(el):
                el.remove(child)
            el.text = ""
    if css_text:
        style = ET.Element(f"{{{SVG_NS}}}style")
        style.text = clean_css(css_text)
        root.insert(0, style)
    ET.register_namespace("", SVG_NS)
    svg = ET.tostring(root, encoding="unicode")
    return {
        "svg": svg,
        "image": data_uri(svg),
        "width": width,
        "height": height,
        "anchors": anchors,
        "symbols": {},
        "source": {"link": source["link"], "title": source["title"]},
        "floorplan_card": source.get("card"),
    }


def preview_svg(drawing):
    """The drawing with a marker on every anchor, coloured by review status (panel preview)."""
    colors = {
        "verified": "#34d399",
        "accepted": "#34d399",
        "template": "#38bdf8",
        "candidate": "#fbbf24",
    }
    w, h = drawing["width"], drawing["height"]
    marks = []
    for a in drawing["anchors"].values():
        color = colors.get(a.get("status"))
        if not color:
            continue
        dash = ' stroke-dasharray="4 3"' if a.get("status") == "candidate" else ""
        tw = 9 * len(a["tag"]) + 12
        x = a["x"] - (
            tw / 2 if a.get("anchor") == "middle" else tw if a.get("anchor") == "end" else 0
        )
        marks.append(
            f'<g><rect x="{x:.1f}" y="{a["y"] - 11:.1f}" width="{tw}" height="22" rx="5" '
            f'fill="#0b131b" fill-opacity=".85" stroke="{color}" stroke-width="2"{dash}/>'
            f'<text x="{x + 6:.1f}" y="{a["y"] + 5:.1f}" fill="{color}" font-size="13" '
            f'font-weight="700" font-family="monospace">{escape(a["tag"])}</text></g>'
        )
    image = escape(drawing["image"], quote=True)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="0 0 {w} {h}"><image href="{image}" x="0" y="0" width="{w}" height="{h}"/>'
        + "".join(marks)
        + "</svg>"
    )
    return data_uri(svg)


def review(drawing, record, template):
    bindings = bindings_of(record, template)
    out = []
    for p in template["points"]:
        a = drawing["anchors"].get(p["tag"], {})
        status = a.get("status") or ("unmapped" if p["tag"] not in bindings else "unplaced")
        if p["tag"] not in bindings:
            status = "unmapped"
        out.append(
            {
                "tag": p["tag"],
                "label": p["label"],
                "entity_id": bindings.get(p["tag"]),
                "status": status,
                "element": a.get("element"),
            }
        )
    return out


# ---- systems -----------------------------------------------------------------------------


def system_overview(system, members):
    """Overview drawing of a system. members: [(record, template)] in the saved order.

    Lines are drawn only for confirmed connections; without any, equipment is shown grouped.
    """
    cols = 3 if len(members) > 4 else 2 if len(members) > 1 else 1
    used_ports = {}
    for conn in system.get("connections", []):
        for end in ("from", "to"):
            used_ports.setdefault(conn[end]["equipment"], set()).add(conn[end]["port"])
    most = 1
    for record, template in members:
        shown = [p for p in pid.ports(template) if p["id"] in used_ports.get(record["id"], ())]
        for side in ("in", "out"):
            most = max(most, len([p for p in shown if p["direction"] == side]))
    values = {record["id"]: key_points(record, template) for record, template in members}
    rows_v = max([len(v) for v in values.values()] + [0])
    port_top = 92 + 26 * rows_v + 16
    bw, bh, gx, gy = 300, port_top + 22 * most + 10, 90, 80
    rows = (len(members) + cols - 1) // cols
    width = max(1200, 80 + cols * bw + (cols - 1) * gx)
    height = 150 + rows * bh + (rows - 1) * gy + 90
    boxes, ports_at = {}, {}
    parts, dots = [], []
    for i, (record, template) in enumerate(members):
        r, c = divmod(i, cols)
        x = 40 + c * (bw + gx) + (width - 80 - cols * bw - (cols - 1) * gx) / 2
        y = 110 + r * (bh + gy)
        boxes[record["id"]] = (x, y)
        parts.append(
            f'<g class="eq"><rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="12" '
            f'fill="#131f2a" stroke="#6f8899" stroke-width="2"/>'
            f'<text x="{x + 16}" y="{y + 28}" fill="#e8eef4" font-size="18" font-weight="700">'
            f"{escape(record['name'])}</text>"
            f'<text x="{x + 16}" y="{y + 48}" fill="#7d8fa1" font-size="12">'
            f"{escape(template['name'])}</text>"
            f'<text x="{x + 16}" y="{y + 72}" fill="#7d8fa1" font-size="12">Health</text>'
            + "".join(
                f'<text x="{x + 16}" y="{y + 96 + 26 * k}" fill="#7d8fa1" font-size="11">'
                f"{escape(label)}</text>"
                for k, (label, _tag) in enumerate(values[record["id"]])
            )
            + "</g>"
        )
        used = set()
        for conn in system.get("connections", []):
            for end in ("from", "to"):
                if conn[end]["equipment"] == record["id"]:
                    used.add(conn[end]["port"])
        shown = [p for p in pid.ports(template) if p["id"] in used]
        for side in ("in", "out"):
            plist = [p for p in shown if p["direction"] == side]
            for k, port in enumerate(plist):
                px = x if side == "in" else x + bw
                py = y + port_top + k * 22
                color = pid.MEDIA[port["medium"]]["color"]
                ports_at[(record["id"], port["id"])] = (px, py, y)
                dots.append(
                    f'<circle cx="{px}" cy="{py}" r="6" fill="{color}" stroke="#e8eef4"/>'
                    f'<text x="{px + (12 if side == "in" else -12)}" y="{py + 4}" fill="#a5b4c3" '
                    f'font-size="11" text-anchor="{"start" if side == "in" else "end"}">'
                    f"{escape(port['label'])}</text>"
                )
    lines, paths = [], []
    for n, conn in enumerate(system.get("connections", [])):
        a = ports_at.get((conn["from"]["equipment"], conn["from"]["port"]))
        b = ports_at.get((conn["to"]["equipment"], conn["to"]["port"]))
        if not a or not b:
            continue
        spec = pid.MEDIA[conn["medium"]]
        dash = f' stroke-dasharray="{spec["dash"]}"' if spec["dash"] else ""
        x1, x2 = a[0] + 20 + 14 * n, b[0] - 20 - 14 * n
        if a[2] == b[2] and x2 > x1:  # same row, target to the right: through the gap
            mid = (a[0] + b[0]) / 2
            d = f"M{a[0]} {a[1]} H{mid} V{b[1]} H{b[0]}"
        else:  # down the gutter under the source row, across, then into the inlet
            gutter = a[2] + bh + gy / 2 - 14 + 14 * n
            d = f"M{a[0]} {a[1]} H{x1} V{gutter} H{x2} V{b[1]} H{b[0]}"
        paths.append((n, d, conn["medium"]))
        lines.append(
            f'<path d="{d}" fill="none" stroke="{spec["color"]}" '
            f'stroke-width="{min(spec["width"], 6)}" stroke-linejoin="round" '
            f'stroke-linecap="round"{dash}/>'
        )
    group = ""
    if not lines:
        group = (
            f'<rect x="24" y="92" width="{width - 48}" height="{height - 180}" rx="16" fill="none" '
            f'stroke="#4b5d70" stroke-width="2" stroke-dasharray="10 6"/>'
            f'<text x="40" y="{height - 70}" fill="#7d8fa1" font-size="13">Grouped · no confirmed '
            f"connections between this equipment</text>"
        )
    legend, lx = [], 40
    for medium in (
        "water",
        "hot_water",
        "chilled_water",
        "condenser_water",
        "steam",
        "condensate",
        "air",
        "signal",
    ):
        spec = pid.MEDIA[medium]
        dash = f' stroke-dasharray="{spec["dash"]}"' if spec["dash"] else ""
        legend.append(
            f'<line x1="{lx}" y1="{height - 30}" x2="{lx + 24}" y2="{height - 30}" '
            f'stroke="{spec["color"]}" stroke-width="{min(spec["width"], 8)}"{dash}/>'
            f'<text x="{lx + 30}" y="{height - 26}" fill="#8494a5" font-size="12">'
            f"{escape(spec['label'])}</text>"
        )
        lx += 50 + 7 * len(spec["label"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="Roboto, Segoe UI, sans-serif"><rect width="{width}" height="{height}" '
        f'fill="#0d151d"/><text x="28" y="42" fill="#e8eef4" font-size="22" font-weight="700">'
        f"{escape(system['name'])}</text>"
        f'<text x="28" y="66" fill="#7d8fa1" font-size="13">System overview · monitoring only · '
        f"{len(members)} equipment · {len(lines)} confirmed connections</text>"
        + group
        + "".join(parts)
        + "".join(lines)
        + "".join(dots)
        + "".join(legend)
        + "</svg>"
    )
    return {
        "svg": svg,
        "width": width,
        "height": height,
        "boxes": boxes,
        "box": (bw, bh),
        "paths": paths,
        "values": values,
    }


def key_points(record, template, limit=4):
    """[(label, tag)] shown inside a system box: mapped trend points first, then other mapped
    analog feedback, at most ``limit``."""
    bound = bindings_of(record, template)
    by_tag = {p["tag"]: p for p in template["points"]}
    order = [t for t in template.get("trends") or [] if t in by_tag]
    order += [
        p["tag"]
        for p in template["points"]
        if p["data_type"] == "analog" and p["role"] == "feedback" and p["tag"] not in order
    ]
    out = []
    for tag in order:
        if tag in bound and len(out) < limit:
            label = by_tag[tag]["label"]
            out.append((label if len(label) <= 32 else label[:31] + "…", tag))
    return out


def connection_flow(conn, members_by_id, drawings):
    """Conditions that animate a system connection: the run proofs (else openings) of the
    flows of either end that carry the same medium family as the connection."""
    family = pid.CONNECTION_MEDIA[conn["medium"]]
    proofs, opening = [], []
    for end in ("from", "to"):
        eid = conn[end]["equipment"]
        record, template = members_by_id[eid]
        drawing = (drawings.get(eid) or (None, None))[0] or {}
        bound = bindings_of(record, template)
        for flow in (drawing.get("flows") or {}).values():
            if not any(pid.CONNECTION_MEDIA.get(m) == family for _d, m in flow["paths"]):
                continue
            proofs += [bound[t] for t in flow["proofs"] if bound.get(t)]
            opening += [bound[t] for t in flow["open"] if bound.get(t)]
    proofs = list(dict.fromkeys(proofs))
    if proofs:
        conds = [{"condition": "state", "entity": e, "state": "on"} for e in proofs]
        return conds if len(conds) == 1 else [{"condition": "or", "conditions": conds}]
    if opening:
        return [{"condition": "numeric_state", "entity": opening[0], "above": 0.5}]
    return None


def system_config(
    system, members, drawings, health, url_path, pages=None, style="native", problems=None
):
    """Lovelace config: overview tab plus one tab per equipment, each from its own record.

    ``pages`` ({equipment_id: view}) are the members' full machine pages; without them each tab
    is the simple monitoring view. ``style`` 'enhanced' draws the overview like the machine
    pages (navigation, banner with member health and key values)."""
    over = system_overview(system, members)
    w, h = over["width"], over["height"]
    by_id = {record["id"]: (record, template) for record, template in members}
    elements = []
    connections = system.get("connections", [])
    for n, d, medium in over["paths"]:
        conditions = connection_flow(connections[n], by_id, drawings)
        if conditions:
            elements.append(
                {
                    "type": "conditional",
                    "conditions": conditions,
                    "elements": [
                        {
                            "type": "image",
                            "image": data_uri(flow_svg([(d, medium)], w, h)),
                            "style": {
                                "left": "50%",
                                "top": "50%",
                                "width": "100%",
                                "transform": "translate(-50%, -50%)",
                                "pointer-events": "none",
                            },
                            **tap(None),
                        }
                    ],
                }
            )
    labels = []
    for record, template in members:
        x, y = over["boxes"][record["id"]]
        entity = health.get(record["id"])
        if entity:
            labels.append(_label(entity, x + 70, y + 68, w, h))
        bound = bindings_of(record, template)
        for k, (_label_text, tag) in enumerate(over["values"][record["id"]]):
            labels.append(_label(bound[tag], x + over["box"][0] - 16, y + 92 + 26 * k, w, h, "end"))
        elements.append(
            {
                "type": "icon",
                "icon": "mdi:arrow-right-circle",
                "title": f"Open {record['name']}",
                "style": {
                    "left": _pct(x + over["box"][0] - 24, w),
                    "top": _pct(y + 24, h),
                    "color": "#38bdf8",
                    "--mdc-icon-size": "clamp(12px, 2vw, 26px)",
                },
                "tap_action": {
                    "action": "navigate",
                    "navigation_path": f"/{url_path}/{record['id']}",
                },
                **NO_ACTIONS,
            }
        )
    elements += screen_labels(labels, w)

    def end_text(end):
        record, template = by_id[end["equipment"]]
        labels = {p["id"]: p["label"] for p in pid.ports(template)}
        return f"{record['name']} · {labels.get(end['port'], end['port'])}"

    conn_rows = [
        f"- {end_text(c['from'])} → {end_text(c['to'])} ({pid.MEDIA[c['medium']]['label']})"
        for c in connections
    ]
    overview_card = {
        "type": "picture-elements",
        "image": data_uri(over["svg"]),
        "elements": elements,
    }
    if style == "enhanced":
        from . import page

        values = {}
        for record, template in members:
            bound = bindings_of(record, template)
            units = {p["tag"]: p["engineering_unit"] for p in template["points"]}
            values[record["id"]] = [
                (label, bound[tag], units.get(tag)) for label, tag in over["values"][record["id"]]
            ]
        overview_cards = page.system_cards(
            system,
            members,
            overview_card,
            [row[2:] for row in conn_rows],
            health,
            problems or {},
            values,
            url_path,
        )
    else:
        overview_cards = [
            {
                "type": "markdown",
                "content": f"## {system['name']}\n\nSystem overview · monitoring only\n\n"
                + ("\n".join(conn_rows) if conn_rows else "Grouped: no confirmed connections."),
            },
            overview_card,
        ]
    views = [
        {
            "title": "Overview",
            "path": "system",
            "type": "panel",
            "icon": "mdi:sitemap",
            "cards": [{"type": "vertical-stack", "cards": overview_cards}],
        }
    ]
    if style == "enhanced":
        views[0]["background"] = "#0a1017"
    for record, template in members:
        drawing, source = drawings[record["id"]]
        if pages and record["id"] in pages:
            views.append({**pages[record["id"]], "path": record["id"]})
        else:
            views.append(equipment_view(record, template, drawing, source, path=record["id"]))
    return {"title": system["name"], "views": views}
