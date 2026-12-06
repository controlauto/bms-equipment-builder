"""Detailed equipment symbols for generated P&ID drawings.

Original artwork (no site drawings are copied): an end-suction pump with TEFC motor, a
centrifugal fan on spring isolators, an axial cooling-tower fan and a shell-and-tube heat
exchanger. Each symbol is drawn in local coordinates and placed with a transform, and exists in
three looks: ``idle`` (neutral, the static drawing), ``run`` and ``fault``. The run and fault
looks are separate images that a dashboard shows over the drawing only while the run proof or
fault entity is on, so the drawing never claims a state it cannot prove.
"""

from __future__ import annotations

import base64

DEFS = """<defs>
<linearGradient id="bg_metal" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#26323d"/><stop offset=".38" stop-color="#5d778a"/><stop offset=".56" stop-color="#8aa3b4"/><stop offset="1" stop-color="#22303b"/></linearGradient>
<linearGradient id="bg_metalv" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#26323d"/><stop offset=".3" stop-color="#6a8497"/><stop offset=".5" stop-color="#8fa8b9"/><stop offset="1" stop-color="#1d2933"/></linearGradient>
<linearGradient id="bg_cast" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#435a6b"/><stop offset=".55" stop-color="#2d3e4c"/><stop offset="1" stop-color="#1a2630"/></linearGradient>
<radialGradient id="bg_eye" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#173142"/><stop offset="1" stop-color="#07131b"/></radialGradient>
<linearGradient id="bg_shell" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#2a353e"/><stop offset=".2" stop-color="#55646f"/><stop offset=".42" stop-color="#9aa6ad"/><stop offset=".7" stop-color="#5a6771"/><stop offset="1" stop-color="#202932"/></linearGradient>
<linearGradient id="bg_head" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#232c34"/><stop offset=".32" stop-color="#46535d"/><stop offset=".7" stop-color="#2f3a43"/><stop offset="1" stop-color="#1a2229"/></linearGradient>
<linearGradient id="bg_flange" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#28323a"/><stop offset=".5" stop-color="#56636d"/><stop offset="1" stop-color="#232c34"/></linearGradient>
<linearGradient id="bg_steel" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#3b4c59"/><stop offset=".5" stop-color="#6c8395"/><stop offset="1" stop-color="#2a3843"/></linearGradient>
</defs>"""

ART_CSS = """
.art .shadow{fill:#000;opacity:.35}.art .base{fill:#22303b;stroke:#6f8899;stroke-width:1.2}
.art .bolt{fill:#c3d2dc;stroke:#141c22;stroke-width:.6}.art .flange{fill:url(#bg_metal);stroke:#8aa2b3;stroke-width:1}
.art .cast{fill:url(#bg_cast);stroke:#6f8899;stroke-width:2;stroke-linejoin:round}
.art .hi{fill:none;stroke:#b2c6d3;stroke-width:1.5;opacity:.4;stroke-linecap:round}
.art .eye{fill:url(#bg_eye);stroke:#8aa2b3;stroke-width:1.8}.art .blade{fill:#5b7385;stroke:#0b1a24;stroke-width:.7}
.art .hub{fill:#9fb4c3;stroke:#e2ecf2;stroke-width:1}
.art .motor{fill:url(#bg_metalv);stroke:#6f8899;stroke-width:2}.art .fins line{stroke:#1c2933;stroke-width:1.7;opacity:.75}
.art .bell{fill:#3a4f60;stroke:#7d96a8;stroke-width:.8}.art .tbox{fill:#34495a;stroke:#7d96a8;stroke-width:1}
.art .plate{fill:#c9d6df;opacity:.85}.art .cover{fill:#2e4050;stroke:#7d96a8;stroke-width:1.5}
.art .slots line{stroke:#0b141b;stroke-width:2;stroke-linecap:round}.art .led{fill:#4b5d70}
.art .guard{fill:#a2520c;stroke:#f59e0b;stroke-width:1.4}.art .gslots line{stroke:#3b1d06;stroke-width:2.2;stroke-linecap:round}
.art .frame{fill:url(#bg_cast);stroke:#6f8899;stroke-width:1.5}.art .spring{fill:none;stroke:#9fb0c0;stroke-width:1.6}
.art .belt{stroke:#11181e;stroke-width:5;stroke-linecap:round}.art .pulley{fill:#7d96a8;stroke:#1c2933}
.art .ring{fill:none;stroke:#8aa2b3;stroke-width:3}.art .shroud{fill:#122230;stroke:#6f8899;stroke-width:1.5}
.art .stack{fill:url(#bg_steel);stroke:#6f8899;stroke-width:2}.art .prop{fill:#5b7385;stroke:#0b1a24;stroke-width:.8}
.art .shell{fill:url(#bg_shell);stroke:#5f6d77;stroke-width:1.5}.art .head{fill:url(#bg_head);stroke:#56636d;stroke-width:1.5}
.art .gflange{fill:url(#bg_flange);stroke:#5f6d77;stroke-width:1}.art .nozzle{fill:url(#bg_head);stroke:#56636d;stroke-width:1.2}
.art .saddle{fill:#262f37;stroke:#4f5c66;stroke-width:1.2;stroke-linejoin:round}.art .window{fill:#0a1720}
.art .wframe{fill:none;stroke:#66747e;stroke-width:1.5}.art .baffle{fill:#4b6275;opacity:.9}
.art .tube{stroke:#3e5366;stroke-width:3.5;stroke-linecap:round}.art .sfill{opacity:.22}
.art .sidelbl{fill:#6b7f93;font-size:10px;font-weight:700;letter-spacing:.08em}
.art.run .cast,.art.run .motor,.art.run .stack{stroke:#34d399}.art.run .blade,.art.run .prop{fill:#6ee7b7}
.art.run .led{fill:#34d399}.art.run .eye{stroke:#34d399}.art.run .ring{stroke:#34d399}
.art.fault .cast,.art.fault .motor,.art.fault .stack{stroke:#f87171}.art.fault .blade,.art.fault .prop{fill:#7f1d1d}
.art.fault .led{fill:#f87171}.art.fault .ring{stroke:#f87171}
@keyframes bk{50%{opacity:.25}}.art.fault .led,.art.fault .cast,.art.fault .motor{animation:bk 1s infinite}
"""

# Local bounding boxes (x0, y0, x1, y1) of each symbol before scaling/mirroring.
BOXES = {
    "pump": (-42, -60, 168, 48),
    "fan": (-110, -80, 72, 98),
    "axial": (-78, -58, 78, 34),
}


def _spin(seconds):
    """Rotation about the local origin (the wheel centre), only in the run look."""
    return (
        '<animateTransform attributeName="transform" type="rotate" from="0" to="360" '
        f'dur="{seconds}s" repeatCount="indefinite"/>'
    )


def _bolts(points, r=1.4):
    return "".join(f'<circle class="bolt" cx="{x}" cy="{y}" r="{r}"/>' for x, y in points)


def pump_body(spin=False):
    """End-suction pump on a baseplate; origin = volute centre, suction left, discharge up.
    ``spin`` turns the impeller (run look only)."""
    blades = "".join(
        f'<path class="blade" transform="rotate({a})" d="M2 -4 Q4 -11 -2 -16 L1.5 -17 Q8.5 -11 6 -3 Z"/>'
        for a in range(0, 360, 51)
    )
    fins = "".join(f'<line x1="{x}" y1="-20" x2="{x}" y2="20"/>' for x in range(88, 140, 5))
    slots = "".join(f'<line x1="148" y1="{y}" x2="157" y2="{y}"/>' for y in range(-12, 13, 6))
    return (
        '<ellipse class="shadow" cx="64" cy="45" rx="104" ry="5"/>'
        '<rect class="base" x="-32" y="32" width="196" height="9" rx="2"/>'
        + _bolts([(-24, 36.5), (36, 36.5), (96, 36.5), (156, 36.5)])
        # suction nozzle and flange (left)
        + '<rect class="cast" x="-32" y="-9" width="9" height="18"/>'
        '<rect class="flange" x="-40" y="-15" width="7" height="30" rx="1.5"/>'
        + _bolts([(-36.5, -10), (-36.5, 10)])
        # discharge nozzle and flange (up)
        + '<rect class="cast" x="-11" y="-50" width="22" height="26"/>'
        '<rect class="flange" x="-17" y="-57" width="34" height="7" rx="1.5"/>'
        + _bolts([(-11, -53.5), (11, -53.5)])
        # volute with cut-water towards the discharge
        + '<path class="cast" d="M-24 -7 C-22 -22 -11 -30 2 -30 C19 -30 30 -17 30 0 '
        'C30 18 17 30 0 30 C-13 30 -23 21 -24 8 Z"/>'
        '<path class="hi" d="M-16 -20 C-8 -27 10 -27 19 -19"/>'
        '<rect class="base" x="-14" y="27" width="28" height="5" rx="1"/>'
        '<circle class="eye" r="18"/><g class="rotor">'
        + blades
        + '<circle class="hub" r="4.2"/>'
        + (_spin(0.7) if spin else "")
        + "</g>"
        # bearing frame, coupling guard
        + '<path class="frame" d="M28 -11 H58 V11 H28 Z"/>'
        '<rect class="base" x="37" y="11" width="13" height="21" rx="1"/>'
        '<rect class="guard" x="58" y="-15" width="23" height="30" rx="4"/>'
        '<g class="gslots"><line x1="63" y1="-10" x2="63" y2="10"/><line x1="69" y1="-10" '
        'x2="69" y2="10"/><line x1="75" y1="-10" x2="75" y2="10"/></g>'
        # TEFC motor
         + '<rect class="base" x="90" y="24" width="12" height="8" rx="1"/>'
        '<rect class="base" x="124" y="24" width="12" height="8" rx="1"/>'
        '<rect class="motor" x="81" y="-24" width="64" height="48" rx="7"/>'
        '<g class="fins">' + fins + "</g>"
        '<rect class="bell" x="81" y="-22" width="6" height="44" rx="2"/>'
        '<rect class="bell" x="139" y="-22" width="6" height="44" rx="2"/>'
        '<rect class="plate" x="104" y="-7" width="19" height="11" rx="1"/>'
        '<rect class="tbox" x="103" y="-36" width="21" height="12" rx="2"/>'
        '<circle class="led" cx="113.5" cy="-30" r="3.3"/>'
        '<path class="cover" d="M145 -20 H155 Q163 -20 163 -12 V12 Q163 20 155 20 H145 Z"/>'
        '<g class="slots">' + slots + "</g>"
    )


def fan_body(spin=False):
    """Centrifugal fan with scroll housing, belt drive and spring isolators; origin = wheel.
    ``spin`` turns the wheel (run look only)."""
    blades = "".join(
        f'<path class="blade" transform="rotate({a})" d="M4 -10 C7 -17 6 -24 1 -29 L5 -30 '
        f'C11 -24 12 -16 8 -9 Z"/>'
        for a in range(0, 360, 30)
    )
    springs = "".join(
        f'<path class="spring" d="M{x} 72 l6 3 l-12 3 l12 3 l-12 3 l12 3 l-6 3"/>'
        for x in (-84, -34, 46)
    )
    fins = "".join(f'<line x1="{x}" y1="28" x2="{x}" y2="54"/>' for x in range(-88, -48, 5))
    return (
        '<ellipse class="shadow" cx="-16" cy="96" rx="98" ry="6"/>'
        '<rect class="base" x="-104" y="64" width="180" height="8" rx="2"/>'
        + springs
        + '<rect class="base" x="-108" y="90" width="188" height="6" rx="2"/>'
        '<rect class="motor" x="-96" y="22" width="52" height="38" rx="6"/>'
        '<g class="fins">' + fins + "</g>"
        '<rect class="tbox" x="-82" y="11" width="20" height="11" rx="2"/>'
        '<circle class="led" cx="-72" cy="16.5" r="3.2"/>'
        '<path class="belt" d="M-70 38 L-6 2"/><circle class="pulley" cx="-70" cy="40" r="6.5"/>'
        '<path class="cast" d="M-44 -54 C-10 -76 36 -58 48 -22 C56 0 48 28 29 44 '
        'C9 62 -28 61 -51 39 C-73 17 -73 -19 -57 -44 Q-51 -51 -44 -54 Z"/>'
        '<path class="cast" d="M31 -54 H66 V-10 H48 Z"/>'
        '<rect class="flange" x="64" y="-58" width="8" height="52" rx="1.5"/>'
        '<path class="hi" d="M-40 -51 Q-2 -68 31 -41"/>'
        '<path class="base" d="M-42 46 V64 M32 44 V64" stroke="#6f8899" stroke-width="3"/>'
        '<circle class="ring" r="45"/><circle class="eye" r="35"/>'
        '<circle class="shroud" r="31"/><g class="rotor">'
        + blades
        + '<circle class="hub" r="9"/><circle class="bolt" r="3.4"/>'
        + (_spin(1.1) if spin else "")
        + "</g>"
        + _bolts(
            [(42, 0), (30, 30), (0, 42), (-30, 30), (-42, 0), (-30, -30), (0, -42), (30, -30)], 1.8
        )
    )


def axial_body(spin=False):
    """Cooling-tower fan: fan stack with propeller, hub and gear drive; origin = hub.
    ``spin`` sweeps the propeller seen from the side (run look only)."""
    sweep = (
        '<animateTransform attributeName="transform" type="scale" values="1 1;0.12 1;1 1" '
        'dur="0.45s" repeatCount="indefinite"/>'
        if spin
        else ""
    )
    return (
        '<path class="stack" d="M-70 30 L-62 -22 H62 L70 30 Z"/>'
        '<ellipse class="shroud" cx="0" cy="-22" rx="62" ry="9"/>'
        '<g class="rotor">'
        '<path class="prop" d="M0 -26 C-18 -40 -52 -38 -60 -30 C-48 -24 -18 -22 0 -26 Z"/>'
        '<path class="prop" d="M0 -26 C18 -40 52 -38 60 -30 C48 -24 18 -22 0 -26 Z"/>'
        + sweep
        + "</g>"
        '<circle class="hub" cx="0" cy="-26" r="7"/>'
        '<rect class="motor" x="-14" y="-12" width="28" height="22" rx="4"/>'
        '<rect class="tbox" x="-6" y="-56" width="12" height="9" rx="2"/>'
        '<circle class="led" cx="0" cy="-51.5" r="2.6"/>'
        '<path class="hi" d="M-54 -14 L-58 24"/>'
    )


def place(body, x, y, scale=1.0, mirror=False, state="idle", key=""):
    sx = -scale if mirror else scale
    return (
        f'<g class="art {state}" data-art="{key}" transform="translate({x} {y}) scale({sx} {scale})">'
        f"{body}</g>"
    )


def symbol_overlay(kind, state, scale=1.0, mirror=False):
    """Standalone SVG of one symbol in its run or fault look, with its drawing-space size."""
    x0, y0, x1, y1 = BOXES[kind]
    if mirror:
        x0, x1 = -x1, -x0
    w, h = (x1 - x0) * scale, (y1 - y0) * scale
    body = {"pump": pump_body, "fan": fan_body, "axial": axial_body}[kind](spin=state == "run")
    # viewBox from 0,0 with the symbol translated inside: renderers agree on this form.
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}" height="{h:.1f}" '
        f'viewBox="0 0 {w:.1f} {h:.1f}"><style>{ART_CSS}</style>{DEFS}'
        + place(body, -x0 * scale, -y0 * scale, scale, mirror, state)
        + "</svg>"
    )
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode("ascii")
    return {"image": uri, "x0": x0 * scale, "y0": y0 * scale, "w": w, "h": h}


def heat_exchanger(x, y, w, h, shell="steam"):
    """Shell-and-tube exchanger, (x, y) top-left of the shell. Returns (svg, nozzles)."""
    cy = y + h / 2
    win_x, win_y, win_w, win_h = x + 18, y + 18, w - 36, h - 36
    tubes = "".join(
        f'<line class="tube" x1="{win_x}" y1="{ty:.1f}" x2="{win_x + win_w}" y2="{ty:.1f}"/>'
        for ty in [win_y + 12 + i * (win_h - 24) / 6 for i in range(7)]
    )
    baffles = "".join(
        f'<rect class="baffle" x="{win_x + win_w * f:.1f}" y="{win_y if i % 2 == 0 else win_y + win_h * 0.27:.1f}" '
        f'width="4" height="{win_h * 0.73:.1f}"/>'
        for i, f in enumerate((0.16, 0.38, 0.6, 0.82))
    )
    fill = {"steam": "#9a6d3d", "hot_water": "#94533e", "primary": "#5b6b7b"}.get(shell, "#5b6b7b")
    bolts = []
    for fx in (x - 4, x + w + 4):
        bolts += [(fx, y + 6), (fx, y + 26), (fx, y + h - 26), (fx, y + h - 6)]
    head = 26
    svg = (
        f'<g class="art hx"><ellipse class="shadow" cx="{x + w / 2}" cy="{y + h + 30}" rx="{w * 0.62}" ry="7"/>'
        + "".join(
            f'<path class="saddle" d="M{sx - 22} {y + h - 2} Q{sx} {y + h + 6} {sx + 22} {y + h - 2} '
            f'L{sx + 18} {y + h + 24} H{sx - 18} Z"/>'
            f'<rect class="base" x="{sx - 28}" y="{y + h + 24}" width="56" height="5" rx="1"/>'
            for sx in (x + w * 0.22, x + w * 0.78)
        )
        + f'<path class="head" d="M{x - 8} {y} H{x - head} Q{x - head - 22} {y + 3} {x - head - 22} {y + 30} '
        f'V{y + h - 30} Q{x - head - 22} {y + h - 3} {x - head} {y + h} H{x - 8} Z"/>'
        f'<path class="head" d="M{x + w + 8} {y} H{x + w + head} Q{x + w + head + 22} {y + 3} '
        f"{x + w + head + 22} {y + 30} V{y + h - 30} Q{x + w + head + 22} {y + h - 3} {x + w + head} "
        f'{y + h} H{x + w + 8} Z"/>'
        f'<rect class="shell" x="{x}" y="{y - 8}" width="{w}" height="{h + 16}" rx="3"/>'
        + "".join(
            f'<rect class="gflange" x="{fx}" y="{y - 10}" width="7" height="{h + 20}" rx="1.5"/>'
            for fx in (x - 8, x - 1, x + w - 6, x + w + 1)
        )
        + _bolts(bolts, 2.3)
        + f'<rect class="window" x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="5"/>'
        f'<rect class="sfill" x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="5" fill="{fill}"/>'
        + baffles
        + tubes
        + f'<rect class="wframe" x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="5"/>'
        # nozzles: tube side left/right, shell side top/bottom
        f'<rect class="nozzle" x="{x - head - 42}" y="{cy - 11}" width="20" height="22"/>'
        f'<rect class="gflange" x="{x - head - 48}" y="{cy - 17}" width="6" height="34" rx="1"/>'
        f'<rect class="nozzle" x="{x + w + head + 22}" y="{cy - 11}" width="20" height="22"/>'
        f'<rect class="gflange" x="{x + w + head + 42}" y="{cy - 17}" width="6" height="34" rx="1"/>'
        f'<rect class="nozzle" x="{x + w * 0.7 - 9}" y="{y - 24}" width="18" height="16"/>'
        f'<rect class="gflange" x="{x + w * 0.7 - 14}" y="{y - 29}" width="28" height="5" rx="1"/>'
        f'<rect class="nozzle" x="{x + w * 0.25 - 9}" y="{y + h + 8}" width="18" height="16"/>'
        f'<rect class="gflange" x="{x + w * 0.25 - 14}" y="{y + h + 24}" width="28" height="5" rx="1"/>'
        "</g>"
    )
    nozzles = {
        "tube_in": (x - head - 48, cy),
        "tube_out": (x + w + head + 48, cy),
        "shell_in": (x + w * 0.7, y - 29),
        "shell_out": (x + w * 0.25, y + h + 29),
    }
    return svg, nozzles
