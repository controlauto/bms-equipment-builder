"""Generic P&ID drawings for equipment templates (monitoring only).

Every template gets a process drawing built from its own points: a symbol is drawn only when
the template has the points that belong to it (a cooling-only AHU shows a cooling coil and no
heating coil, a duplex station two pumps in parallel). Each point of the template gets an
anchor: a value box next to its symbol, or a slot in the "Other points" strip when the drawing
has no symbol for it. Nothing is guessed from entity names: anchors come from template tags.

The SVG holds no live values. Dashboards place Home Assistant state labels on the anchors, so
"Unmapped" (no binding, drawn here), "Unavailable" (Home Assistant state) and a valid zero
(Home Assistant state) stay distinct.
"""

from __future__ import annotations

from html import escape

W, H = 1200, 700
SLOT_TOP = 584
BG = "#0d151d"
INK = "#e8eef4"
MUTED = "#7d8fa1"
LINE = "#6f8899"
MEDIA = {
    "water": {"label": "Water", "color": "#476b85", "width": 8, "dash": ""},
    "hot_water": {"label": "Hot water", "color": "#945442", "width": 8, "dash": ""},
    "chilled_water": {"label": "Chilled water", "color": "#3488b2", "width": 8, "dash": ""},
    "condenser_water": {"label": "Condenser water", "color": "#447e6b", "width": 8, "dash": ""},
    "steam": {"label": "Steam", "color": "#91693b", "width": 8, "dash": ""},
    "condensate": {"label": "Condensate", "color": "#4a5a68", "width": 6, "dash": "10 6"},
    "air": {"label": "Air", "color": "#2c3d4c", "width": 34, "dash": ""},
    "primary": {"label": "Primary medium", "color": "#5b6b7b", "width": 8, "dash": "14 6"},
    "signal": {"label": "Signal", "color": "#a78bfa", "width": 2, "dash": "4 4"},
}
# Media a system connection may carry, and the drawing family of each one.
CONNECTION_MEDIA = {
    "water": "water",
    "hot_water": "water",
    "chilled_water": "water",
    "condenser_water": "water",
    "steam": "steam",
    "condensate": "condensate",
    "air": "air",
    "signal": "signal",
}


def _e(value):
    return escape("" if value is None else str(value), quote=True)


class Sheet:
    """Drawing under construction: SVG parts, point anchors and status symbols."""

    def __init__(self, record, template):
        self.record = record
        self.template = template
        self.points = {p["tag"]: p for p in template["points"]}
        self.bound = {
            tag: b.get("entity_id")
            for tag, b in record.get("bindings", {}).items()
            if b.get("entity_id") and tag in self.points
        }
        self.parts = []
        self.anchors = {}
        self.symbols = {}
        self.media = set()

    def has(self, *tags):
        return any(t in self.points for t in tags)

    # ---- primitives -------------------------------------------------------------------
    def add(self, svg):
        self.parts.append(svg)

    def text(self, x, y, value, cls="lbl", anchor="start"):
        self.add(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}">{_e(value)}</text>')

    def pipe(self, d, medium, arrow_at=None):
        m = MEDIA[medium]
        self.media.add(medium)
        dash = f' stroke-dasharray="{m["dash"]}"' if m["dash"] else ""
        self.add(
            f'<path class="pipe {medium}" d="{d}" fill="none" stroke="{m["color"]}" '
            f'stroke-width="{m["width"]}" stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
        if arrow_at:
            x, y, direction = arrow_at
            glyph = {"r": "→", "l": "←", "u": "↑", "d": "↓"}[direction]
            self.text(x, y, glyph, "flowarr", "middle")

    def signal(self, x1, y1, x2, y2):
        self.add(f'<path class="sig" d="M{x1} {y1} L{x2} {y2}"/>')

    def inst(self, x, y, code, num="", alarm=False):
        cls = "inst alarm-capable" if alarm else "inst"
        self.add(
            f'<g class="{cls}"><circle cx="{x}" cy="{y}" r="22"/>'
            f'<line x1="{x - 22}" y1="{y}" x2="{x + 22}" y2="{y}"/>'
            f'<text class="itag" x="{x}" y="{y - 5}">{_e(code)}</text>'
            f'<text class="inum" x="{x}" y="{y + 15}">{_e(num)}</text></g>'
        )

    def box(self, tag, x, y, w=156, label=None):
        """Value box for one template point; skipped when the template has no such point."""
        if tag not in self.points or tag in self.anchors:
            return False
        label = label or self.points[tag]["label"]
        self.add(
            f'<g class="vbox" data-tag="{_e(tag)}"><rect x="{x}" y="{y}" width="{w}" height="46" '
            f'rx="8"/><text class="vlbl" x="{x + 10}" y="{y + 16}">{_e(label[:30])}</text>'
            + (
                ""
                if tag in self.bound
                else f'<text class="unmapped" x="{x + 10}" y="{y + 37}">Unmapped</text>'
            )
            + "</g>"
        )
        self.anchors[tag] = {
            "tag": tag,
            "label": label,
            "x": x + 10,
            "y": y + 31,
            "kind": "value",
            "entity_id": self.bound.get(tag),
        }
        return True

    def valve(self, x, y, vertical=False, name="CV"):
        if vertical:
            body = (
                f'<path class="vbody" d="M{x - 14} {y - 16} L{x + 14} {y - 16} L{x - 14} {y + 16} '
                f'L{x + 14} {y + 16} Z"/>'
            )
            stem = f'<line class="stem" x1="{x}" y1="{y}" x2="{x + 30}" y2="{y}"/>'
            act = f'<path class="act" d="M{x + 30} {y - 16} A16 16 0 0 1 {x + 30} {y + 16} Z"/>'
        else:
            body = (
                f'<path class="vbody" d="M{x - 16} {y - 14} L{x - 16} {y + 14} L{x + 16} {y - 14} '
                f'L{x + 16} {y + 14} Z"/>'
            )
            stem = f'<line class="stem" x1="{x}" y1="{y}" x2="{x}" y2="{y - 30}"/>'
            act = f'<path class="act" d="M{x - 16} {y - 30} A16 16 0 0 1 {x + 16} {y - 30} Z"/>'
        self.add(f'<g class="valve">{body}{stem}{act}</g>')
        if name:
            self.text(x + (52 if vertical else 24), y - (0 if vertical else 34), name, "etag")

    def trap(self, x, y):
        self.add(
            f'<g class="trap"><rect x="{x - 14}" y="{y - 14}" width="28" height="28" rx="3"/>'
            f'<text x="{x}" y="{y + 5}">T</text></g>'
        )

    def pump(self, x, y, key, name, cmd=None, proof=None, fault=None, amps=None):
        """Centrifugal pump. Running is shown only from a mapped run proof, never a command."""
        self.add(
            f'<g class="pump" data-pump="{_e(key)}"><circle class="casing" cx="{x}" cy="{y}" '
            f'r="24"/><path class="impeller" d="M{x - 12} {y + 16} L{x + 22} {y - 8}"/>'
            f'<path class="outlet" d="M{x} {y - 24} H{x + 26}"/></g>'
        )
        self.text(x, y + 44, name, "ptag", "middle")
        self.symbols[key] = {
            "kind": "pump",
            "x": x,
            "y": y,
            "proof": proof if proof in self.points else None,
            "command": cmd if cmd in self.points else None,
            "fault": fault if fault in self.points else None,
        }

    def fan(self, x, y, key, name, cmd=None, proof=None, fault=None):
        self.add(
            f'<g class="fan" data-fan="{_e(key)}"><circle class="casing" cx="{x}" cy="{y}" r="30"/>'
            + "".join(
                f'<path class="blade" transform="rotate({a} {x} {y})" '
                f'd="M{x} {y} q8 -14 0 -26 q-8 12 0 26z"/>'
                for a in (0, 120, 240)
            )
            + "</g>"
        )
        if name:
            self.text(x, y + 50, name, "ptag", "middle")
        self.symbols[key] = {
            "kind": "fan",
            "x": x,
            "y": y,
            "proof": proof if proof in self.points else None,
            "command": cmd if cmd in self.points else None,
            "fault": fault if fault in self.points else None,
        }

    def coil(self, x, y, kind, name):
        color = {"heat": "#a6553f", "cool": "#3997c6", "steam": "#a6763f"}[kind]
        zig = " ".join(f"L{x + (8 if i % 2 else -8)} {y - 28 + i * 7}" for i in range(9))
        self.add(
            f'<g class="coil {kind}"><rect x="{x - 16}" y="{y - 32}" width="32" height="64" rx="3" '
            f'stroke="{color}"/><path d="M{x} {y - 32} {zig}" stroke="{color}"/></g>'
        )
        self.text(x, y + 50, name, "ctag", "middle")

    def damper(self, x, y, name, vertical=False):
        if vertical:
            blades = "".join(
                f'<line x1="{x - 18}" y1="{y + d}" x2="{x + 18}" y2="{y + d}"/>'
                for d in (-12, 0, 12)
            )
        else:
            blades = "".join(
                f'<line x1="{x + d}" y1="{y - 18}" x2="{x + d}" y2="{y + 18}"/>'
                for d in (-12, 0, 12)
            )
        self.add(
            f'<g class="damper"><rect x="{x - 22}" y="{y - 24}" width="44" height="48" rx="3"/>'
            f"{blades}</g>"
        )
        if name:
            self.text(x, y - 32, name, "ctag", "middle")

    def filter(self, x, y):
        pleat = " ".join(f"L{x + (7 if i % 2 else -7)} {y - 30 + i * 7.5}" for i in range(9))
        self.add(
            f'<g class="filt"><rect x="{x - 14}" y="{y - 30}" width="28" height="60" rx="3"/>'
            f'<path d="M{x} {y - 30} {pleat}"/></g>'
        )
        self.text(x, y + 48, "Filter", "ctag", "middle")

    def vessel(self, x, y, w, h, name, cls="vessel", rx=None):
        rx = min(h, w) / 3 if rx is None else rx
        self.add(
            f'<g class="{cls}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx:.0f}"/></g>'
        )
        if name:
            self.text(x + w / 2, y + h + 22, name, "etag", "middle")

    def device(self, x, y, w, h, name, sub=""):
        self.add(f'<g class="device"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10"/></g>')
        self.text(x + w / 2, y + h / 2 - (4 if sub else -5), name, "etag", "middle")
        if sub:
            self.text(x + w / 2, y + h / 2 + 16, sub, "lbl", "middle")

    # ---- finishing --------------------------------------------------------------------
    def finish(self):
        """Put every remaining template point in the 'Other points' strip."""
        rest = [t for t in self.points if t not in self.anchors]
        if rest:
            self.text(28, SLOT_TOP - 8, "Other points", "sect")
        per_row, w = 6, 186
        for i, tag in enumerate(rest[:18]):
            row, col = divmod(i, per_row)
            self.box(tag, 28 + col * (w + 4), SLOT_TOP + row * 50, w - 6)
            self.anchors[tag]["kind"] = "slot"
        height = max(H, SLOT_TOP + 50 * ((len(rest) + per_row - 1) // per_row) + 40)
        return height

    def svg(self):
        height = self.finish()
        legend = []
        lx = 28
        for medium in [m for m in MEDIA if m in self.media]:
            spec = MEDIA[medium]
            dash = f' stroke-dasharray="{spec["dash"]}"' if spec["dash"] else ""
            legend.append(
                f'<line x1="{lx}" y1="0" x2="{lx + 26}" y2="0" stroke="{spec["color"]}" '
                f'stroke-width="{min(spec["width"], 8)}"{dash}/>'
                f'<text x="{lx + 32}" y="4">{_e(spec["label"])}</text>'
            )
            lx += 44 + 7 * len(spec["label"])
        legend.append(
            f'<circle cx="{lx + 6}" cy="0" r="6" fill="#34d399"/>'
            f'<text x="{lx + 18}" y="4">Run proof on</text>'
        )
        title = f"{self.record.get('name', '')} · {self.template['name']}"
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" '
            f'class="pidsvg" font-family="Roboto, Segoe UI, sans-serif">'
            f"<style>{CSS}</style>"
            f'<rect class="bg" x="0" y="0" width="{W}" height="{height}"/>'
            f'<text class="title" x="28" y="40">{_e(title)}</text>'
            f'<text class="sub" x="28" y="62">Generated P&amp;ID · monitoring only · values live '
            f"in Home Assistant</text>"
            + "".join(self.parts)
            + f'<g class="legend" transform="translate(0 {height - 18})">{"".join(legend)}</g>'
            + "</svg>"
        ), height


CSS = """
.bg{fill:#0d151d}.title{fill:#e8eef4;font-size:20px;font-weight:700}
.sub,.lbl{fill:#7d8fa1;font-size:13px}.sect{fill:#9fb0c0;font-size:13px;font-weight:700}
.flowarr{fill:#9fb0c0;font-size:16px;font-weight:800}
.etag{fill:#e8eef4;font-size:15px;font-weight:700}.ptag,.ctag{fill:#e8eef4;font-size:14px;font-weight:700}
.vbox rect{fill:#0b131b;stroke:#243445}.vlbl{fill:#7d8fa1;font-size:12px}
.unmapped{fill:#5b6b7b;font-size:14px;font-style:italic}
.inst circle{fill:#0f1a24;stroke:#9fb0c0;stroke-width:2}.inst line{stroke:#9fb0c0;stroke-width:1.5}
.itag,.inum{fill:#e8eef4;font-size:12px;font-weight:700;text-anchor:middle}.inum{font-size:10px;fill:#a5b4c3}
.sig{fill:none;stroke:#6b7f93;stroke-width:1.5;stroke-dasharray:5 4}
.valve .vbody{fill:#1b2733;stroke:#cbd5e1;stroke-width:2;stroke-linejoin:round}
.valve .stem{stroke:#cbd5e1;stroke-width:2.5}.valve .act{fill:#1b2733;stroke:#cbd5e1;stroke-width:2}
.trap rect{fill:#0d151d;stroke:#7d8fa1;stroke-width:2}.trap text{fill:#9fb0c0;font-size:13px;text-anchor:middle;font-weight:700}
.pump .casing,.fan .casing{fill:#1b2733;stroke:#6f8899;stroke-width:2.5}
.pump .impeller,.pump .outlet{stroke:#6f8899;stroke-width:3;fill:none}
.fan .blade{fill:#4b6275;stroke:#6f8899}
.coil rect{fill:#0f1a24;stroke-width:2}.coil path{fill:none;stroke-width:2}
.damper rect{fill:#0f1a24;stroke:#7d8fa1;stroke-width:2}.damper line{stroke:#9fb0c0;stroke-width:2}
.filt rect{fill:#0f1a24;stroke:#7d8fa1;stroke-width:2}.filt path{fill:none;stroke:#9fb0c0;stroke-width:1.5}
.vessel rect{fill:#1b2733;stroke:#6f8899;stroke-width:2}.device rect{fill:#131f2a;stroke:#6f8899;stroke-width:2}
.casingbox{fill:none;stroke:#243445;stroke-width:2;stroke-dasharray:6 4}
.legend text{fill:#8494a5;font-size:12px;font-weight:600}
"""


# ---- families ---------------------------------------------------------------------------


def _hx(s):
    tid = s.template["id"]
    steam = tid == "hx_steam"
    water = tid == "hx_water"
    primary = "steam" if steam else "hot_water" if water else "primary"
    # Heat exchanger shell
    s.vessel(470, 250, 260, 110, "")
    s.text(690, 392, "Heat exchanger", "etag", "start")
    s.text(600, 276, "TUBES · SECONDARY WATER", "lbl", "middle")
    s.text(
        600,
        344,
        "SHELL · STEAM" if steam else "SHELL · PRIMARY WATER" if water else "SHELL · PRIMARY",
        "lbl",
        "middle",
    )
    # Primary supply with control valve (on the primary line, above the shell)
    s.pipe("M1170 120 H640 V250", primary, (1000, 108, "l"))
    s.text(
        1170,
        100,
        "Steam supply" if steam else "Primary hot water supply" if water else "Primary supply",
        "lbl",
        "end",
    )
    s.valve(640, 180, vertical=True, name="")
    s.text(600, 186, "CV", "etag", "end")
    s.box("VALVE_CMD", 716, 150, 160, label="Valve command")
    s.box("VALVE_FB", 884, 150, 190, label="Valve position (measured)")
    if steam:
        # Condensate through a trap
        s.pipe("M560 360 V470 H40", "condensate", (60, 460, "l"))
        s.trap(560, 420)
        s.text(40, 490, "Condensate return", "lbl")
    else:
        s.pipe("M560 360 V470 H40", primary, (60, 460, "l"))
        s.text(40, 490, "Primary water return" if water else "Primary return", "lbl")
    # Secondary loop: return in, two pumps in parallel, through the tubes, supply out
    s.pipe("M40 300 H140", "water", (124, 322, "r"))
    s.text(40, 280, "Return from building", "lbl")
    s.pipe("M140 300 V200 H200 M140 300 V400 H200", "water")
    s.pipe("M290 200 H340 V300 M290 400 H340 V300 H470", "water")
    s.pipe("M730 300 H1170", "water", (1160, 288, "r"))
    s.text(1170, 330, "Supply to building", "lbl", "end")
    s.pump(245, 200, "pump_a", "Pump A", "PUMP_A_CMD", "PUMP_A_PROOF")
    s.pump(245, 400, "pump_b", "Pump B", "PUMP_B_CMD", "PUMP_B_PROOF")
    s.box("PUMP_A_CMD", 170, 96, 140, "Pump A command")
    s.box("PUMP_A_PROOF", 316, 96, 140, "Pump A run proof")
    s.box("PUMP_A_AMPS", 316, 146, 140, "Pump A current")
    s.box("PUMP_B_CMD", 170, 470 + 40, 140, "Pump B command")
    s.box("PUMP_B_PROOF", 316, 470 + 40, 140, "Pump B run proof")
    s.box("PUMP_B_AMPS", 316, 420, 140, "Pump B current")
    # Instruments on supply and return
    s.signal(1000, 300, 1000, 340)
    s.inst(1000, 362, "TT", "SWT")
    s.box("SWT", 1030, 340, 150, "Supply temp")
    s.signal(1080, 300, 1080, 260)
    s.inst(1080, 238, "TSH", "TRIP")
    s.box("HIGH_TEMP_TRIP", 1030, 400, 150, "High temp trip")
    s.box("WATER_SP", 1030, 456, 150, "Supply setpoint")
    s.signal(100, 300, 100, 340)
    s.inst(100, 362, "TT", "RWT")
    s.box("RWT", 40, 392, 140, "Return temp")
    s.inst(880, 380, "PDT", "DP")
    s.signal(880, 358, 880, 300)
    s.box("WATER_DP", 820, 410, 150, "Diff. pressure")
    s.box("OAT", 1030, 512, 150, "Outdoor air")
    s.box("LEAD", 760, 512, 150, "Lead pump")


def _ahu(s):
    heat = s.has("HTG_VALVE_CMD")
    cool = s.has("CLG_VALVE_CMD")
    s.add('<rect class="casingbox" x="250" y="210" width="760" height="200" rx="12"/>')
    s.pipe("M40 340 H1170", "air", (1150, 318, "r"))
    s.pipe("M1170 120 H330 V340", "air", (1150, 162, "l"))
    s.pipe("M330 120 H40", "air", (60, 162, "l"))
    s.text(40, 384, "Outdoor air", "lbl")
    s.text(90, 166, "Exhaust air", "lbl")
    s.text(1120, 166, "Return air", "lbl", "end")
    s.text(1170, 384, "Supply air", "lbl", "end")
    s.damper(120, 340, "OA damper")
    s.box("OA_DAMPER", 50, 400, 140, "OA damper")
    s.damper(330, 240, "", vertical=True)
    s.text(300, 244, "RA damper", "ctag", "end")
    s.box("RA_DAMPER", 360, 216, 130, "RA damper")
    s.inst(230, 450, "TT", "OAT")
    s.signal(230, 428, 230, 357)
    s.box("OAT", 200, 490, 140, "Outdoor air")
    s.filter(440, 340)
    s.inst(440, 450, "PDT", "FLT")
    s.box("FILTER_DP", 360, 490, 140, "Filter DP")
    s.inst(500, 450, "TT", "MAT")
    s.signal(500, 428, 500, 357)
    s.box("MAT", 504, 490, 140, "Mixed air")
    x = 580
    for present, kind, tag, name, short in (
        (heat, "heat", "HTG_VALVE_CMD", "Heating coil", "HV"),
        (cool, "cool", "CLG_VALVE_CMD", "Cooling coil", "CHV"),
    ):
        if not present:
            continue
        s.coil(x, 340, kind, name)
        s.valve(x, 252, name="")
        s.text(x + 22, 238, short, "ctag")
        s.box(tag, x - 60, 150, 124, "Heating valve cmd" if kind == "heat" else "Cooling valve cmd")
        x += 130
    s.inst(x - 10, 450, "TSL", "FRZ")
    s.signal(x - 10, 428, x - 10, 357)
    s.box("FREEZE_TRIP", 650, 490, 130, "Freeze trip")
    s.fan(860, 340, "supply_fan", "Supply fan", "SF_CMD", "SF_PROOF")
    s.box("SF_CMD", 760, 236, 120, "SF command")
    s.box("SF_PROOF", 884, 236, 140, "SF run proof")
    s.box("VFD_SPEED", 786, 490, 130, "VFD speed")
    s.fan(600, 120, "return_fan", "", "RF_CMD", "RF_PROOF")
    s.text(560, 82, "Return fan", "ptag", "end")
    s.box("RF_CMD", 640, 50, 125, "RF command")
    s.box("RF_PROOF", 770, 50, 125, "RF run proof")
    s.inst(960, 450, "TT", "SAT")
    s.signal(960, 428, 960, 357)
    s.box("SAT", 922, 490, 130, "Supply air")
    s.inst(1070, 280, "PSH", "STAT")
    s.signal(1070, 302, 1070, 323)
    s.box("STATIC_LIMIT", 1040, 200, 140, "High static")
    s.inst(1100, 450, "PT", "DSP")
    s.signal(1100, 428, 1100, 357)
    s.box("DUCT_STATIC", 1058, 490, 130, "Duct static")
    s.box("DUCT_STATIC_SP", 1058, 540, 130, "Duct static SP")
    s.inst(960, 120, "TT", "RAT")
    s.box("RAT", 900, 50, 125, "Return air")
    s.box("OCC_MODE", 1030, 50, 140, "Occupancy")
    s.box("VAV_REQUESTS", 922, 540, 130, "VAV requests")


def _vav(s):
    s.pipe("M40 300 H700", "air", (680, 278, "r"))
    s.text(40, 270, "Primary air", "lbl")
    s.damper(200, 300, "VAV damper")
    s.box("ACTUATOR_FB", 140, 380, 150, "Damper position")
    s.inst(120, 220, "FT", "CFM")
    s.signal(120, 242, 120, 283)
    s.box("AIRFLOW", 150, 196, 150, "Airflow")
    s.coil(360, 300, "heat", "")
    s.text(360, 254, "Reheat coil", "ctag", "middle")
    s.pipe("M350 332 V470 H300 M370 332 V470 H420", "hot_water")
    s.valve(350, 420, vertical=True, name="")
    s.text(330, 424, "RV", "ctag", "end")
    s.box("HEAT_DEMAND", 440, 450, 150, "Heat demand")
    s.inst(520, 220, "TT", "DAT")
    s.signal(520, 242, 520, 283)
    s.box("DAT", 550, 196, 150, "Discharge air")
    s.add('<rect class="casingbox" x="760" y="150" width="400" height="320" rx="14"/>')
    s.text(960, 180, "Zone", "etag", "middle")
    s.pipe("M700 300 H760", "air")
    s.box("ZONE_TEMP", 790, 200, 160, "Zone temp")
    s.box("ZONE_SP", 970, 200, 160, "Zone setpoint")
    s.box("HEAT_SP", 790, 260, 160, "Heating SP")
    s.box("COOL_SP", 970, 260, 160, "Cooling SP")
    s.box("OCCUPANCY", 790, 320, 160, "Occupancy")
    s.box("ZONE_FAULT", 970, 320, 160, "Zone fault")


def _pumps(s):
    n = 3 if s.has("P3_CMD") else 2 if s.has("P2_CMD") else 1
    ys = {1: [300], 2: [240, 400], 3: [200, 320, 440]}[n]
    s.pipe("M40 300 H200", "water", (150, 324, "r"))
    s.text(40, 280, "Suction header", "lbl")
    if n > 1:
        s.pipe(f"M200 {ys[0]} V{ys[-1]}", "water")
        s.pipe(f"M560 {ys[-1]} V{ys[0]}", "water")
    s.pipe(f"M560 {ys[0]} V120 H1170", "water", (1150, 108, "r"))
    s.text(1170, 150, "Discharge header to system", "lbl", "end")
    for i, y in enumerate(ys, start=1):
        p = f"P{i}"
        s.pipe(f"M200 {y} H336 M384 {y} H560", "water")
        s.pump(360, y, f"pump_{i}", f"Pump {i}", f"{p}_CMD", f"{p}_PROOF", f"{p}_FAULT")
        by = y - 23
        s.box(f"{p}_CMD", 600, by, 120, f"{p} command")
        s.box(f"{p}_PROOF", 724, by, 120, f"{p} run proof")
        s.box(f"{p}_FAULT", 848, by, 110, f"{p} fault")
        s.box(f"{p}_AMPS", 962, by, 100, f"{p} current")
        s.box(f"{p}_RUNTIME", 1066, by, 110, f"{p} runtime")
    if s.has("SPEED_CMD", "SPEED_FB"):
        vy = max(100, ys[0] - 150)
        s.device(60, vy, 120, 50, "VFD", "")
        s.signal(180, vy + 25, 340, ys[0] - 18)
        s.text(120, vy - 10, "Speed drive · Pump 1" if n > 1 else "Speed drive", "lbl", "middle")
        s.box("SPEED_CMD", 600, 500, 140, "Speed command")
        s.box("SPEED_FB", 744, 500, 140, "Speed feedback")
    s.inst(1000, 120, "PT", "DIS")
    s.box("PRESSURE", 860, 46, 150, "Discharge pressure")
    s.box("LEAD", 1020, 46, 150, "Lead pump")


def _chiller(s):
    variable = s.template["id"] == "chiller_variable_primary"
    s.device(500, 230, 220, 170, "Chiller", "Evaporator · Condenser")
    # Chilled water to and from the load
    s.pipe("M500 270 H40", "chilled_water", (60, 294, "l"))
    s.pipe("M40 400 H500", "chilled_water", (90, 388, "r"))
    s.text(40, 250, "CHW supply to load", "lbl")
    s.text(40, 430, "CHW return from load", "lbl")
    s.pump(380, 400, "primary_pump", "Primary pump", None, "PRIMARY_PROOF")
    s.pipe("M260 270 V400", "chilled_water")
    if variable:
        s.valve(260, 335, vertical=True, name="")
        s.text(296, 316, "Bypass valve", "lbl")
    else:
        s.text(268, 340, "Decoupler", "lbl")
        s.pump(140, 270, "secondary_pump", "Secondary pump", None, "SECONDARY_PROOF")
    s.inst(200, 215, "FT", "FLOW")
    s.signal(200, 237, 200, 266)
    s.inst(440, 215, "TT", "CHWS")
    s.signal(440, 237, 440, 266)
    s.box("SECONDARY_PROOF", 40, 140, 140, "Secondary proof")
    s.box("CHW_FLOW", 186, 140, 120, "CHW flow")
    s.box("CHWS", 312, 140, 130, "CHW supply")
    s.box("CHILLER_ENABLE", 500, 140, 108, "Enable")
    s.box("CHILLER_RUN", 612, 140, 108, "Run status")
    s.inst(100, 450, "TT", "CHWR")
    s.signal(100, 428, 100, 404)
    s.inst(220, 450, "DPT", "DP")
    s.box("CHWR", 40, 500, 130, "CHW return")
    s.box("CHW_DP", 176, 500, 120, "CHW DP")
    s.box("PRIMARY_PROOF", 310, 500, 150, "Primary proof")
    s.box("CHILLER_FAULT", 500, 500, 108, "Fault")
    s.box("CHILLER_CAPACITY", 612, 500, 108, "Capacity")
    # Condenser water to and from the tower
    s.pipe("M720 270 H1170", "condenser_water", (1150, 294, "r"))
    s.pipe("M1170 400 H720", "condenser_water", (1150, 388, "l"))
    s.text(1170, 250, "CW to tower", "lbl", "end")
    s.text(1170, 430, "CW from tower", "lbl", "end")
    s.inst(850, 215, "TT", "CWL")
    s.signal(850, 237, 850, 266)
    s.box("CWR", 880, 140, 150, "CW leaving chiller")
    s.inst(850, 450, "TT", "CWE")
    s.signal(850, 428, 850, 404)
    s.box("CWS", 880, 500, 150, "CW entering chiller")


def _tower(s):
    cells = 2 if s.template["id"] == "tower_multi" else 1
    for c in range(cells):
        x0 = 380 + c * 300
        s.vessel(x0, 220, 240, 220, f"Cell {c + 1}", "vessel", rx=10)
        key = "fan" if c == 0 else "fan_2"
        s.fan(
            x0 + 120,
            150,
            key,
            "Fan" if c == 0 else "Fan 2",
            *(("FAN_CMD", "FAN_PROOF") if c == 0 else (None, "CELL2_PROOF", "CELL2_FAULT")),
        )
    s.box("FAN_CMD", 380, 72, 120, "Fan command")
    s.box("FAN_PROOF", 504, 72, 120, "Fan run proof")
    if cells == 2:
        s.box("CELL2_PROOF", 680, 72, 120, "Cell 2 proof")
        s.box("CELL2_FAULT", 804, 72, 120, "Cell 2 fault")
    if s.template["id"] == "tower_vfd" or s.has("SPEED_FB"):
        s.device(160, 110, 110, 50, "VFD")
        s.signal(270, 135, 440, 180)
        s.box("SPEED_FB", 160, 170, 130, "Fan speed")
    s.pipe("M40 260 H380", "condenser_water", (60, 248, "r"))
    s.text(40, 240, "CW return (hot)", "lbl")
    s.pipe(f"M{380 + cells * 300 - 60} 420 H1170", "condenser_water", (1150, 408, "r"))
    s.text(1170, 450, "CW supply (cooled)", "lbl", "end")
    s.inst(160, 330, "TT", "CWR")
    s.signal(160, 308, 160, 264)
    s.box("CWR", 40, 370, 130, "CW return")
    s.inst(1000, 360, "TT", "CWS")
    s.signal(1000, 382, 1000, 416)
    s.box("CWS", 1030, 330, 130, "CW supply")
    s.inst(300, 470, "LT", "SUMP")
    s.box("SUMP_LEVEL", 200, 500, 130, "Sump level")
    s.box("MAKEUP_STATUS", 340, 500, 140, "Make-up water")
    s.box("FREEZE_STATUS", 484, 500, 140, "Freeze protection")
    s.inst(1000, 200, "TT", "WB")
    s.box("WB", 1030, 176, 130, "Wet bulb")


def _perimeter(s):
    s.pipe("M40 250 H300", "hot_water", (60, 238, "r"))
    s.text(40, 230, "Hot water supply", "lbl")
    s.valve(340, 250, name="ZV")
    s.box("ACTUATOR_FB", 300, 150, 150, "Valve position")
    s.pipe("M372 250 H700 V420 H40", "hot_water", (60, 408, "l"))
    s.text(40, 450, "Hot water return", "lbl")
    s.add(
        '<g class="radiator">'
        + "".join(
            f'<line x1="{x}" y1="236" x2="{x}" y2="264" stroke="#9fb0c0"/>'
            for x in range(440, 680, 10)
        )
        + "</g>"
    )
    s.text(560, 290, "Perimeter radiation", "ctag", "middle")
    s.add('<rect class="casingbox" x="760" y="150" width="400" height="320" rx="14"/>')
    s.text(
        960,
        180,
        "Zone" + (" · outdoor reset" if s.template["id"] == "perimeter_reset" else ""),
        "etag",
        "middle",
    )
    s.box("ZONE_TEMP", 790, 210, 160, "Zone temp")
    s.box("ZONE_SP", 970, 210, 160, "Zone setpoint")
    s.box("HEAT_DEMAND", 790, 280, 160, "Heat demand")
    s.box("OCCUPANCY", 970, 280, 160, "Occupancy")
    s.box("ZONE_FAULT", 790, 350, 160, "Zone fault")


def _steam(s):
    feedwater2 = s.has("FW_PUMP2_PROOF")
    s.device(80, 200, 220, 170, "Boiler")
    s.box("BOILER_ENABLE", 80, 110, 108, "Enable")
    s.box("BOILER_PROOF", 192, 110, 108, "Run proof")
    s.box("BURNER_FAULT", 80, 390, 108, "Burner fault")
    s.inst(330, 150, "PT", "STM")
    s.box("STEAM_PRESSURE", 360, 96, 150, "Steam pressure")
    s.inst(420, 200, "PSH", "HI")
    s.box("HIGH_PRESSURE", 450, 176, 140, "High pressure")
    s.pipe("M300 230 H1170", "steam", (1150, 218, "r"))
    s.text(1170, 210, "Steam header to load", "lbl", "end")
    s.pipe("M700 230 V300", "steam")
    s.vessel(620, 300, 300, 120, "Deaerator tank")
    s.inst(960, 330, "LT", "LVL")
    s.box("DA_LEVEL", 990, 300, 150, "DA level")
    s.inst(960, 390, "LSLL", "LL")
    s.box("LOW_LOW_LEVEL", 990, 360, 150, "Low-low level")
    s.box("DA_PRESSURE", 630, 250, 130, "DA pressure")
    s.box("DA_TEMP", 780, 250, 130, "DA temperature")
    s.pipe("M1170 470 H920 V420", "condensate", (1150, 458, "l"))
    s.text(1170, 500, "Condensate return", "lbl", "end")
    s.box("CONDENSATE_STATUS", 990, 510, 160, "Condensate pump")
    ys = [470, 540] if feedwater2 else [500]
    s.pipe(f"M700 420 V{ys[-1]}", "water")
    for i, y in enumerate(ys, start=1):
        s.pipe(f"M700 {y} H520 M460 {y} H190 V370", "water")
        proof = "FEEDWATER_PROOF" if i == 1 else "FW_PUMP2_PROOF"
        s.pump(490, y, f"feedwater_{i}", f"FW pump {i}", None, proof)
        s.box(proof, 250, y - 70 if i == 1 else y + 8, 150, f"FW pump {i} proof")
    s.text(200, 560, "Feedwater to boiler", "lbl")


def _vfd(s):
    s.device(160, 220, 180, 140, "VFD", "Drive")
    s.box("RUN_CMD", 160, 110, 120, "Run command")
    s.box("SPEED_CMD", 290, 110, 130, "Speed command")
    s.box("DRIVE_FAULT", 160, 390, 130, "Drive fault")
    s.signal(340, 290, 520, 290)
    s.add('<g class="pump"><circle class="casing" cx="580" cy="290" r="52"/></g>')
    s.text(580, 296, "M", "etag", "middle")
    s.text(580, 370, "Motor", "ptag", "middle")
    s.symbols["motor"] = {
        "kind": "motor",
        "x": 580,
        "y": 290,
        "proof": "RUN_PROOF" if s.has("RUN_PROOF") else None,
        "command": "RUN_CMD" if s.has("RUN_CMD") else None,
        "fault": "DRIVE_FAULT" if s.has("DRIVE_FAULT") else None,
    }
    s.box("RUN_PROOF", 500, 160, 140, "Run proof")
    s.box("SPEED_FB", 660, 160, 140, "Speed feedback")
    s.box("CURRENT", 660, 320, 140, "Motor current")
    s.box("RUNTIME", 660, 376, 140, "Runtime")
    s.pipe("M632 290 H820", "signal")
    s.device(820, 250, 160, 80, "Driven load")


def _alarm(s):
    s.text(28, 110, "Data quality and alarm status", "sect")
    tags = list(s.points)
    for i, tag in enumerate(tags):
        row, col = divmod(i, 3)
        s.box(tag, 28 + col * 380, 130 + row * 70, 360)


FAMILIES = {
    "heat_exchanger": _hx,
    "air_handling_unit": _ahu,
    "hydronic_pump_group": _pumps,
    "chilled_water_plant": _chiller,
    "cooling_tower": _tower,
    "steam_deaerator": _steam,
    "vfd": _vfd,
    "alarm_fdd": _alarm,
}


def render(record, template):
    """{svg, width, height, anchors{tag: {...}}, symbols{key: {...}}} for one equipment."""
    sheet = Sheet(record, template)
    if template["id"] == "vav_reheat":
        _vav(sheet)
    elif template["id"].startswith("perimeter_"):
        _perimeter(sheet)
    else:
        FAMILIES.get(template["family"], _alarm)(sheet)
    svg, height = sheet.svg()
    return {
        "svg": svg,
        "width": W,
        "height": height,
        "anchors": sheet.anchors,
        "symbols": sheet.symbols,
        "media": sorted(sheet.media),
    }


# ---- system ports --------------------------------------------------------------------------


def ports(template):
    """Connection points of one template: [{id, label, medium, direction}].

    A system connection is only drawn between ports that an administrator confirmed.
    """
    tid, fam = template["id"], template["family"]
    out = []

    def port(pid, label, medium, direction):
        out.append({"id": pid, "label": label, "medium": medium, "direction": direction})

    tags = {p["tag"] for p in template["points"]}
    if fam == "heat_exchanger":
        if tid == "hx_steam":
            port("steam_in", "Steam supply", "steam", "in")
            port("condensate_out", "Condensate return", "condensate", "out")
        elif tid == "hx_water":
            port("primary_supply_in", "Primary hot water supply", "hot_water", "in")
            port("primary_return_out", "Primary hot water return", "hot_water", "out")
        else:
            port("primary_steam_in", "Primary steam supply", "steam", "in")
            port("primary_condensate_out", "Primary condensate", "condensate", "out")
            port("primary_water_in", "Primary water supply", "hot_water", "in")
            port("primary_water_out", "Primary water return", "hot_water", "out")
        port("secondary_supply_out", "Secondary supply", "hot_water", "out")
        port("secondary_return_in", "Secondary return", "hot_water", "in")
    elif fam == "air_handling_unit":
        if "HTG_VALVE_CMD" in tags:
            port("heating_coil_supply_in", "Heating coil supply", "hot_water", "in")
            port("heating_coil_return_out", "Heating coil return", "hot_water", "out")
        if "CLG_VALVE_CMD" in tags:
            port("cooling_coil_supply_in", "Cooling coil supply", "chilled_water", "in")
            port("cooling_coil_return_out", "Cooling coil return", "chilled_water", "out")
        port("outdoor_air_in", "Outdoor air", "air", "in")
        port("return_air_in", "Return air", "air", "in")
        port("supply_air_out", "Supply air", "air", "out")
        port("exhaust_air_out", "Exhaust air", "air", "out")
    elif tid == "vav_reheat":
        port("primary_air_in", "Primary air", "air", "in")
        port("reheat_supply_in", "Reheat supply", "hot_water", "in")
        port("reheat_return_out", "Reheat return", "hot_water", "out")
        port("zone_air_out", "Zone air", "air", "out")
    elif tid.startswith("perimeter_"):
        port("hw_supply_in", "Hot water supply", "hot_water", "in")
        port("hw_return_out", "Hot water return", "hot_water", "out")
    elif fam == "hydronic_pump_group":
        port("suction_in", "Suction", "water", "in")
        port("discharge_out", "Discharge", "water", "out")
    elif fam == "chilled_water_plant":
        port("chw_supply_out", "CHW supply", "chilled_water", "out")
        port("chw_return_in", "CHW return", "chilled_water", "in")
        port("cw_to_tower_out", "CW to tower", "condenser_water", "out")
        port("cw_from_tower_in", "CW from tower", "condenser_water", "in")
    elif fam == "cooling_tower":
        port("cw_return_in", "CW return (hot)", "condenser_water", "in")
        port("cw_supply_out", "CW supply (cooled)", "condenser_water", "out")
    elif fam == "steam_deaerator":
        port("steam_out", "Steam header", "steam", "out")
        port("condensate_in", "Condensate return", "condensate", "in")
    port("status_out", "Status signal", "signal", "out")
    port("enable_in", "Enable signal", "signal", "in")
    return out
