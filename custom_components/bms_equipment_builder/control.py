"""Operate mode: guarded writes to the entities of an equipment.

Every write goes through ``write()``:

- only administrators, only entities that belong to the equipment (a command or setpoint
  binding, or a monitored entity of a writable domain);
- never safety points, interlocks, trips, alarm or protection limits, or equipment the
  administrator locked (options); these cannot be unlocked from the panel;
- values are checked against the entity's own limits and options;
- one Home Assistant service call per write, with the operator's context, recorded in the
  activity trail with the value before and after.
"""

from __future__ import annotations

import math
import re

from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError

# Names that mark protection functions. Matching entities are never writable.
PROTECTED = re.compile(
    r"interlock|safety|trip|lockout|e[_ ]?stop|emergency|freeze|failsafe|fail[_ ]safe|burner"
    r"|alarm|auto[_ ]reset|low[_ ]?low|high[_ ]?high"
    r"|(high|low|max|min)\w*(pressure|temp\w*|level|limit)\w*(limit|alarm|trip|cutout)"
    r"|(high|low)[_ ](supply|return|pressure|temp\w*)[_ ]?limit|_limit_(high|low)"
    # thresholds that decide when a fault is declared, and sensor calibration/scaling
    r"|proof[_ ](amps|delay)|min[_ ]ok|calib|_zero|ct[_ ]span|_scale|offset|level[_ ](full|\d+in)"
    # alarm thresholds written as low/high setpoints
    r"|_(low|high)_sp$",
    re.I,
)
BINARY = ("switch", "input_boolean", "fan", "light")
NUMBER = ("number", "input_number")
SELECT = ("select", "input_select")
BUTTON = ("button", "input_button")
POSITION = ("valve", "cover")
CLIMATE = ("climate",)
WRITABLE = BINARY + NUMBER + SELECT + BUTTON + POSITION + CLIMATE
WRITE_ROLES = ("command", "setpoint")


class WriteRefused(HomeAssistantError):
    """A write that the guardrails do not allow."""


def domain_of(entity_id):
    return entity_id.split(".", 1)[0] if isinstance(entity_id, str) else ""


def protected(entity_id, name=""):
    return bool(PROTECTED.search(entity_id or "") or PROTECTED.search(name or ""))


def kind_of(domain):
    if domain in BINARY:
        return "binary"
    if domain in NUMBER:
        return "number"
    if domain in SELECT:
        return "select"
    if domain in BUTTON:
        return "button"
    if domain in POSITION:
        return "position"
    if domain in CLIMATE:
        return "temperature"
    return None


def writable_points(record, template, states, locked=()):
    """Entities of one equipment the operator may write, with their current state and limits.

    states: {entity_id: State-like object with .state and .attributes} (Home Assistant states).
    """
    if record.get("archived") or record["id"] in locked:
        return []
    roles = {p["tag"]: p for p in template["points"]}
    seen, out = set(), []

    def add(entity_id, label, source, tag=None):
        if entity_id in seen:
            return
        seen.add(entity_id)
        domain = domain_of(entity_id)
        if domain not in WRITABLE:
            return
        state = states.get(entity_id)
        name = (state.attributes.get("friendly_name") if state else "") or ""
        if protected(entity_id, name) or protected("", label):
            return
        attrs = dict(state.attributes) if state else {}
        item = {
            "entity_id": entity_id,
            "label": label,
            "tag": tag,
            "source": source,
            "domain": domain,
            "kind": kind_of(domain),
            "state": state.state if state else "unavailable",
            "unit": attrs.get("unit_of_measurement"),
        }
        if item["kind"] == "number":
            item.update(min=attrs.get("min"), max=attrs.get("max"), step=attrs.get("step"))
        elif item["kind"] == "select":
            item["options"] = list(attrs.get("options") or [])
        elif item["kind"] == "temperature":
            item.update(
                min=attrs.get("min_temp"), max=attrs.get("max_temp"), state=attrs.get("temperature")
            )
        elif item["kind"] == "position":
            item["state"] = attrs.get("current_position", item["state"])
        out.append(item)

    for tag, binding in record.get("bindings", {}).items():
        point = roles.get(tag)
        entity = binding.get("entity_id")
        if not point or not entity or point["role"] not in WRITE_ROLES:
            continue
        add(entity, point["label"], "point", tag)
    for item in record.get("monitor_entities", []) or []:
        if item.get("category") in ("setting", "point") and item.get("entity_id"):
            add(item["entity_id"], item.get("label") or item["entity_id"], item["category"])
    return out


def _number(value, item):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise WriteRefused("Enter a number") from exc
    if not math.isfinite(number):
        raise WriteRefused("Enter a number")
    low, high = item.get("min"), item.get("max")
    if low is not None and number < float(low) or high is not None and number > float(high):
        raise WriteRefused(f"Value must be between {low} and {high}")
    return number


def plan(item, command, value=None):
    """(domain, service, data, new value text) for a write; raises WriteRefused."""
    kind, domain, entity = item["kind"], item["domain"], item["entity_id"]
    data = {"entity_id": entity}
    if kind == "binary":
        if command == "toggle":
            command = "off" if item["state"] == "on" else "on"
        if command not in ("on", "off"):
            raise WriteRefused("Use on or off")
        return domain, f"turn_{command}", data, command
    if kind == "number":
        number = _number(value, item)
        return domain, "set_value", {**data, "value": number}, f"{number:g}"
    if kind == "select":
        if value not in item.get("options", []):
            raise WriteRefused("Choose one of the listed options")
        return domain, "select_option", {**data, "option": value}, str(value)
    if kind == "button":
        return domain, "press", data, "pressed"
    if kind == "position":
        number = _number(value, {"min": 0, "max": 100})
        service = "set_valve_position" if domain == "valve" else "set_cover_position"
        return domain, service, {**data, "position": int(round(number))}, f"{number:g} %"
    if kind == "temperature":
        number = _number(value, item)
        return domain, "set_temperature", {**data, "temperature": number}, f"{number:g}"
    raise WriteRefused("This entity cannot be written")


async def write(hass, inventory, equipment_id, entity_id, command, value, user):
    """Perform one guarded write and record it. Returns {entity_id, old, new}."""
    from .model import template_by_id

    record = inventory.get(equipment_id)
    template = template_by_id(inventory.catalog, record["template_id"])
    states = {e: hass.states.get(e) for e in _entities(record)}
    items = {i["entity_id"]: i for i in writable_points(record, template, states, inventory.locked)}
    item = items.get(entity_id)
    if item is None:
        raise WriteRefused(
            "Not writable here: the entity does not belong to this equipment, is a protection "
            "function, or the equipment is locked"
        )
    if item["state"] in ("unavailable", "unknown") and item["kind"] != "button":
        raise WriteRefused("The entity is unavailable")
    domain, service, data, new = plan(item, command, value)
    old = item["state"]
    await hass.services.async_call(
        domain, service, data, blocking=True, context=Context(user_id=user.get("id"))
    )
    inventory.record_event(
        f"write {entity_id}: {old} → {new}", equipment_id, user.get("name") or "unknown"
    )
    return {"entity_id": entity_id, "old": old, "new": new}


def _entities(record):
    out = [b.get("entity_id") for b in record.get("bindings", {}).values() if b.get("entity_id")]
    out += [
        m.get("entity_id") for m in record.get("monitor_entities", []) or [] if m.get("entity_id")
    ]
    return out
