"""Output Auto/Manual overrides on generated P&IDs (through BAS Wire Sheet).

BAS Wire Sheet publishes one Auto/Manual sensor per T3 output it is told to manage, with the
output's own BACnet entity in the attribute ``point_entity_id``, and a page script that turns
an SVG element into a 3-second press-and-hold override (``window.bwsOverride.bind``). The
Builder only places that binding on the drawing; the write, its permissions, locks and the
read-back are Wire Sheet's (``bas_wiresheet.set_output_mode``).

Which drawing symbol belongs to which output is never inferred from names:

* **same entity** – the drawing shows the output's own entity (``point_entity_id``);
* **confirmed** – the engineer linked the mode sensor to the drawing entities in the record
  (``output_overrides``), for drawings that show the output through another entity (a
  template, MQTT or Node-RED copy of the same signal).

Only rules that show exactly the linked entities get the hold, so ducts or banners that
combine other signals are never made operable; a confirmed link may also name the elements
(the symbol and its value box) so that pipes drawn from the same signal stay indicators.
"""

from __future__ import annotations

import copy
import json
import re

RULE_KEY = "bws_override"
BIND_JS = "> window.bwsOverride && window.bwsOverride.bind(element, entity); return true;"
MODE_ATTRS = ("instance", "output", "software_mode", "hw_switch")

# Drawing entities that are feedback from the field (proof, current, faults, alarms) keep their
# own state; everything else a linked symbol shows (the program's command or loop output) is
# replaced by the output's real value while the output is not in Auto. A link may list its
# feedback entities explicitly ("feedback"); otherwise these names are taken as feedback.
FEEDBACK = re.compile(r"(proof|fault|alarm|current|amps|_ok$|_ct\d|_ct_|_status$|_running$)")
EFF_MARK = re.compile(r"/\*bws-eff:([a-z0-9_.]+)\*/")
EFF_JS = (
    "/*bws-eff:{mode}*/const __m = hass.states['{mode}']; const __e = (id) => {{ "
    "const s = hass.states[id]; const m = __m && __m.state; "
    "if (m !== 'manual' && m !== 'hand' && m !== 'off') return s ? s.state : undefined; "
    "const d = /^(binary_sensor|switch|input_boolean)\\./.test(id); "
    "const v = m === 'off' ? 0 : (m === 'hand' && d) ? 1 : Number(__m.attributes.value); "
    "if (Number.isNaN(v)) return s ? s.state : undefined; "
    "return d ? (v > 0 ? 'on' : 'off') : String(v); }}; "
)


def mode_sensors(hass):
    """{entity_id: attributes} of the BAS Wire Sheet output Auto/Manual sensors."""
    found = {}
    if hass is None:
        return found
    for state in hass.states.async_all("sensor"):
        attrs = state.attributes
        if all(k in attrs for k in MODE_ATTRS):
            found[state.entity_id] = dict(attrs)
    return found


def _rule_entities(rule):
    value = rule.get("entities") if rule.get("entities") is not None else rule.get("entity")
    out = []
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict) and isinstance(item.get("entity"), str):
            out.append(item["entity"])
    return out


def _shown(rule):
    """Entities a rule shows, without the Auto/Manual sensor an effective-value rewrite added."""
    ents = _rule_entities(rule)
    mark = EFF_MARK.search(json.dumps(rule.get("state_action") or {}))
    return [e for e in ents if not mark or e != mark.group(1)]


def _effective(rule, mode, commands):
    """Rewrite one display rule so the commands it shows follow the output while not in Auto.

    Returns True when the rule changed. Rules already rewritten, rules that read ``entity``
    other than its state, and rules that show none of the commands are left alone."""
    action = rule.get("state_action")
    if not isinstance(action, dict) or not isinstance(action.get("service_data"), dict):
        return False
    if EFF_MARK.search(json.dumps(action)):
        return False
    own = rule.get("entity") if isinstance(rule.get("entity"), str) else None
    data, changed = {}, False
    for key, text in action["service_data"].items():
        if not isinstance(text, str) or not text.startswith(">"):
            data[key] = text
            continue
        body = text[1:].lstrip()
        new = body
        for cmd in commands:
            for q in ("'", '"'):
                new = new.replace(f"hass.states[{q}{cmd}{q}].state", f"__e('{cmd}')")
        if own in commands:
            new = re.sub(r"\bentity\.state\b", f"__e('{own}')", new)
        if re.search(r"\bentity\.", new) and new != body:
            return False  # the rule reads more of its entity: leave it as drawn
        if new != body:
            changed = True
            new = EFF_JS.format(mode=mode) + new
        data[key] = "> " + new if new != body else text
    if not changed:
        return False
    action["service_data"] = data
    ents = _rule_entities(rule)
    rule.pop("entity", None)
    rule["entities"] = ents + [mode]
    return True


def _conf(card):
    return card.get("config") if isinstance(card.get("config"), dict) else card


def referenced(card):
    """Entities the floorplan card's rules show."""
    rules = _conf(card).get("rules") or []
    return {e for r in rules if isinstance(r, dict) for e in _rule_entities(r)}


def links(record, sensors, shown):
    """[{mode_entity, entities, source}] for one machine and the entities its drawing shows."""
    out, seen = [], set()
    for link in record.get("output_overrides") or []:
        if link.get("off"):
            seen.add(
                link["mode_entity"]
            )  # excluded on purpose: never placed, not even by same entity
            continue
        if link["mode_entity"] in sensors and link["mode_entity"] not in seen:
            seen.add(link["mode_entity"])
            out.append({**link, "source": "confirmed"})
    for eid, attrs in sorted(sensors.items()):
        point = attrs.get("point_entity_id")
        if eid not in seen and isinstance(point, str) and point in shown:
            seen.add(eid)
            out.append({"mode_entity": eid, "entities": [point], "source": "same entity"})
    return out


def candidates(hass, record, sensors):
    """Mode sensors of the controller(s) this machine's bound entities belong to (for review).

    Same Home Assistant device as a bound or monitored entity, nothing else; the engineer
    confirms which drawing entity shows each one.
    """
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    mine = {b.get("entity_id") for b in (record.get("bindings") or {}).values()}
    mine |= {m.get("entity_id") for m in record.get("monitor_entities") or []}
    devices = {e.device_id for e in (reg.async_get(x) for x in mine if x) if e and e.device_id}
    linked = {
        link["mode_entity"] for link in record.get("output_overrides") or [] if not link.get("off")
    }
    excluded = {
        link["mode_entity"]: link.get("reason")
        for link in record.get("output_overrides") or []
        if link.get("off")
    }
    out = []
    order = sorted(sensors.items(), key=lambda kv: (kv[1].get("instance"), kv[1].get("output")))
    for eid, attrs in order:
        point = attrs.get("point_entity_id")
        entry = reg.async_get(point) if isinstance(point, str) else None
        if entry and entry.device_id in devices:
            out.append(
                {
                    "mode_entity": eid,
                    "point": attrs.get("point"),
                    "label": attrs.get("label"),
                    "point_entity_id": point,
                    "locked": attrs.get("locked"),
                    "linked": eid in linked,
                    "excluded": excluded.get(eid),
                }
            )
    return out


def _is_ours(rule):
    if not isinstance(rule, dict) or not isinstance(rule.get("state_action"), dict):
        return False
    data = rule["state_action"].get("service_data")
    return isinstance(data, dict) and RULE_KEY in data


def apply(card, found):
    """Copy of a floorplan card with one hold rule per link; (card, placed)."""
    card = copy.deepcopy(card)
    conf = _conf(card)
    rules = [r for r in conf.get("rules") or [] if not _is_ours(r)]
    placed = []
    for link in found:
        wanted = set(link["entities"])
        elements = []
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            if set(_shown(rule)) != wanted:
                continue
            names = rule.get("elements")
            names = names if isinstance(names, list) else [rule.get("element")]
            elements += [e for e in names if isinstance(e, str) and e not in elements]
        if link.get("elements"):
            # a confirmed link may name the symbols, so pipes or shells showing the same
            # signal stay plain indicators
            elements = [e for e in elements if e in link["elements"]]
        if not elements:
            continue
        feedback = link.get("feedback")
        commands = [
            e
            for e in link["entities"]
            if (e not in feedback if feedback is not None else not FEEDBACK.search(e))
        ]
        for rule in rules:
            names = rule.get("elements") if isinstance(rule, dict) else None
            names = names if isinstance(names, list) else [rule.get("element")]
            if commands and set(names) & set(elements):
                _effective(rule, link["mode_entity"], commands)
        rules.append(
            {
                "entity": link["mode_entity"],
                "elements": elements,
                "tap_action": False,
                "hover_action": False,
                "state_action": {
                    "service": "floorplan.execute",
                    "service_data": {RULE_KEY: BIND_JS},
                },
            }
        )
        placed.append({**link, "elements": elements})
    conf["rules"] = rules
    return card, placed
