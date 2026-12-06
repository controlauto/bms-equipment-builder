"""Monitoring dashboards: per-equipment P&ID views and multi-equipment system views.

Generated views are read-only. They use native cards only (picture-elements, history-graph,
entities with plain rows, markdown) and never carry service calls, toggles, setpoint writes or
JavaScript. Taps open the more-info dialog only for sensors and binary sensors; everything else
has no tap action.

An existing drawing of the same equipment is reused only from a local file of this Home
Assistant (``/local/...``). A live value is placed on that drawing only where an existing view
already binds one of the drawing's elements to exactly the entity of the point (verified).
Elements bound to several entities are offered for administrator review (candidate) and placed
only once accepted. Anything else stays off the drawing and is listed under it.
"""

from __future__ import annotations

import base64
from html import escape
import re
import xml.etree.ElementTree as ET

from . import art, pid

READ_DOMAINS = ("sensor.", "binary_sensor.")
LABEL_STYLE = {
    "color": "#e8eef4",
    "font-size": "clamp(7px, 1.45vw, 19px)",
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


def overlay(drawing, bindings):
    """picture-elements elements for a drawing: state labels on anchors and status icons."""
    w, h = drawing["width"], drawing["height"]
    elements = flow_elements(drawing, bindings)  # under the values and status looks
    for tag, a in drawing["anchors"].items():
        entity = bindings.get(tag)
        if not entity or a.get("status") in ("candidate", "unplaced"):
            continue
        elements.append(_label(entity, a["x"], a["y"], w, h, a.get("anchor", "start")))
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


def equipment_cards(record, template, drawing, source=None):
    """Cards of one equipment view: header, drawing, trends below it, then the point list."""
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
    trend = [
        bindings[t]
        for t in record.get("trend_points") or template.get("trends") or []
        if t in bindings
    ]
    trend = list(dict.fromkeys(trend))
    for i in range(0, len(trend), 6):
        cards.append(
            {
                "type": "history-graph",
                "title": "Trends",
                "hours_to_show": 24,
                "entities": trend[i : i + 6],
            }
        )
    rows, unmapped, off_drawing = [], [], []
    for p in template["points"]:
        entity = bindings.get(p["tag"])
        if not entity:
            unmapped.append(p["label"])
            continue
        rows.append({"type": "simple-entity", "entity": entity, "name": p["label"], **tap(entity)})
        status = drawing["anchors"].get(p["tag"], {}).get("status")
        if status in ("candidate", "unplaced"):
            off_drawing.append(p["label"])
    if rows:
        cards.append(
            {"type": "entities", "title": "Points", "state_color": False, "entities": rows}
        )
    notes = []
    if off_drawing:
        notes.append(
            "**Not placed on the drawing** (association not verified): " + ", ".join(off_drawing)
        )
    if unmapped:
        notes.append("**Unmapped**: " + ", ".join(unmapped))
    if notes:
        cards.append({"type": "markdown", "content": "\n\n".join(notes)})
    return cards


def generic_drawing(record, template):
    drawing = pid.render(record, template)
    for a in drawing["anchors"].values():
        a["status"] = "template" if a.get("entity_id") else "unmapped"
    drawing["image"] = data_uri(drawing["svg"])
    return drawing


def equipment_view(record, template, drawing, source=None, path=None):
    return {
        "title": record["name"],
        "path": path or "overview",
        "type": "panel",
        "icon": "mdi:pipe",
        "cards": [
            {"type": "vertical-stack", "cards": equipment_cards(record, template, drawing, source)}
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


def system_config(system, members, drawings, health, url_path):
    """Lovelace config: overview tab plus one tab per equipment, each from its own record."""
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
    for record, template in members:
        x, y = over["boxes"][record["id"]]
        entity = health.get(record["id"])
        if entity:
            elements.append(_label(entity, x + 70, y + 68, w, h))
        bound = bindings_of(record, template)
        for k, (_label_text, tag) in enumerate(over["values"][record["id"]]):
            elements.append(
                _label(bound[tag], x + over["box"][0] - 16, y + 92 + 26 * k, w, h, "end")
            )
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

    def end_text(end):
        record, template = by_id[end["equipment"]]
        labels = {p["id"]: p["label"] for p in pid.ports(template)}
        return f"{record['name']} · {labels.get(end['port'], end['port'])}"

    conn_rows = [
        f"- {end_text(c['from'])} → {end_text(c['to'])} ({pid.MEDIA[c['medium']]['label']})"
        for c in connections
    ]
    overview_cards = [
        {
            "type": "markdown",
            "content": f"## {system['name']}\n\nSystem overview · monitoring only\n\n"
            + ("\n".join(conn_rows) if conn_rows else "Grouped: no confirmed connections."),
        },
        {"type": "picture-elements", "image": data_uri(over["svg"]), "elements": elements},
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
    for record, template in members:
        drawing, source = drawings[record["id"]]
        views.append(equipment_view(record, template, drawing, source, path=record["id"]))
    return {"title": system["name"], "views": views}
