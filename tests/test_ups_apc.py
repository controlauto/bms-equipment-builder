"""APC Smart-UPS template: the operator page, its settings and the buttons of other units."""

import json
import re
from types import SimpleNamespace

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bms_equipment_builder import equipment_sections, pid, ups, ups_apc
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import template_by_id

PAGE = ups_apc.load_page()
NEEDED = sorted(set(ups.TOKEN.findall(json.dumps(PAGE["cards"]))))
ROWS = [
    r
    for card in PAGE["cards"]
    for group in card.get("cards", [])
    for r in group.get("entities", [])
    if isinstance(r, dict) and "setting" in r
]
FLAGS = ("lostupscomm", "upstempcritical", "externalswitch1")
BASE = {n: n.replace(".", ".lab_ups_") for n in NEEDED}
BASE |= {f"binary_sensor.{f}": f"binary_sensor.lab_ups_{f}" for f in FLAGS}


def unit(writable):
    """Objects of a UPS whose settings are, or are not, writable in Home Assistant."""
    out = dict(BASE)
    for r in ROWS:
        enable = "enable" in r["setting"] or "load_shed_s" in r["setting"]
        enable = enable or r["setting"].endswith("overload")
        kind = (
            ("switch" if enable else "select" if r.get("text") else "number")
            if writable
            else ("binary_sensor" if enable else "sensor")
        )
        out[f"{kind}.{r['setting']}"] = f"{kind}.lab_ups_{r['setting']}"
    return out


RECORD = {
    "id": "ups_lab",
    "name": "UPS Lab",
    "location": "Room `${1}` <b>",
    "template_id": ups_apc.TEMPLATE_ID,
    "controller": {"model": "APC SMT1500C"},
    "bindings": {},
}


def rows_of(view):
    for card in view["cards"][0]["cards"]:
        for group in card.get("cards", []):
            yield from (r for r in group.get("entities", []) if isinstance(r, dict))


def domains(view):
    return {r["entity"].split(".")[0] for r in rows_of(view) if "entity" in r}


def test_page_has_only_this_unit_and_no_site_data():
    view, controls = ups_apc.page_view(RECORD, unit(True), True, PAGE)
    text = json.dumps(view, ensure_ascii=False)
    assert controls and not re.search(r"@[A-Z_]+@|@@", text)
    assert "APC SMT1500C" in text and "${1}" not in text
    assert "externalswitch1" not in text and "lab_ups_upstempcritical" in text
    page = json.dumps(PAGE).lower()
    assert not any(x in page for x in ("boiler", "dataroom", "chiller", "hassio", "10.200", "ahu"))


def test_settings_follow_what_can_be_written():
    view, controls = ups_apc.page_view(RECORD, unit(True), True, PAGE)
    assert controls and {"number", "select", "switch"} <= domains(view)
    assert "write directly to the UPS" in json.dumps(view)
    view, controls = ups_apc.page_view(RECORD, unit(False), True, PAGE)
    assert not controls and not domains(view) & {"number", "select", "switch"}
    assert "write directly to the UPS" not in json.dumps(view)


def test_locked_unit_shows_values_that_cannot_be_changed():
    view, controls = ups_apc.page_view(RECORD, unit(True), False, PAGE)
    assert not controls
    shown = [
        r
        for r in rows_of(view)
        if r.get("entity", "").split(".")[0] in ("number", "select", "switch")
    ]
    assert len(shown) == len(ROWS)
    assert all(
        r["type"] == "custom:button-card" and r["tap_action"] == {"action": "none"} for r in shown
    )


def test_no_outlet_or_power_command_on_the_page():
    text = json.dumps(ups_apc.page_view(RECORD, unit(True), True, PAGE)[0])
    assert (
        '"toggle"' not in text
        and "call-service" not in text
        and "button." not in text.replace("custom:button", "")
    )


def nodes(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from nodes(value)
    elif isinstance(node, list):
        for value in node:
            yield from nodes(value)


def test_cards_follow_only_their_own_ups():
    objects = unit(True)
    view, _ = ups_apc.page_view(RECORD, objects, True, PAGE)
    triggers = [n["triggers_update"] for n in nodes(view) if "triggers_update" in n]
    assert triggers and all(isinstance(t, list) and t for t in triggers)
    assert {e for t in triggers for e in t} <= set(objects.values())
    assert any("binary_sensor.lab_ups_upstempcritical" in t for t in triggers)


def test_data_age_keeps_counting_without_new_data():
    """A card that shows an age has a timer: the age grows when the UPS stops answering."""
    view, _ = ups_apc.page_view(RECORD, unit(True), True, PAGE)
    aged = [
        n
        for n in nodes(view)
        if n.get("type") == "custom:button-card"
        and "Date.now" in json.dumps({k: v for k, v in n.items() if k != "cards"})
    ]
    assert aged and all(n.get("update_timer") for n in aged)


def test_charts_are_loaded_on_request_and_start_hidden():
    view, _ = ups_apc.page_view(RECORD, unit(True), True, PAGE)
    (switch,) = [n for n in nodes(view) if n.get("type") == "custom:bms-pid-switch-card"]
    first, charts = switch["cards"]
    assert "apexcharts" not in json.dumps(first) and "keys" not in switch
    total = json.dumps(view).count('"custom:apexcharts-card"')
    assert total == json.dumps(charts).count('"custom:apexcharts-card"') == 4


def test_no_page_when_an_object_is_missing():
    objects = {k: v for k, v in unit(True).items() if k != "sensor.utility_voltage_1"}
    assert ups_apc.page_view(RECORD, objects, True, PAGE) is None


def test_temperature_unit_is_the_one_of_home_assistant():
    for unit_shown, other in (("°F", "°C"), ("°C", "°F")):
        view, _ = ups_apc.page_view(RECORD, unit(True), True, PAGE, unit_shown)
        text = json.dumps(view, ensure_ascii=False)
        assert unit_shown in text and other not in text


def test_template_points():
    template = template_by_id(load_catalog(), ups_apc.TEMPLATE_ID)
    assert [p["tag"] for p in template["points"]] == list(ups_apc.POINTS)
    assert template["family"] == "ups"
    assert pid.render({"name": "U", "bindings": {}}, template)["svg"]


def add_unit(hass, name, objects, prefix):
    entry = MockConfigEntry(domain="bacnet", title=name)
    entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("bacnet", name)}
    )
    registry = er.async_get(hass)
    out = {}
    for n in objects:
        domain, key = n.split(".")
        e = registry.async_get_or_create(
            domain,
            "bacnet",
            f"{name}_{n}",
            config_entry=entry,
            device_id=dev.id,
            original_name=key.replace("_", " ").capitalize(),
            suggested_object_id=prefix + key,
        )
        hass.states.async_set(e.entity_id, "1", {"friendly_name": key})
        out[n] = e.entity_id
    return out


async def test_page_and_buttons_of_two_units_of_the_same_model(hass):
    objects = [*unit(True), "button.refresh"]
    one = add_unit(hass, "one", objects, "east_plant_apc_smt1000c_")
    two = add_unit(hass, "two", objects, "east_plant_apc_smt1000_2_")
    hass.states.async_set("input_button.east_plant_apc_reset", "unknown")
    template = template_by_id(load_catalog(), ups_apc.TEMPLATE_ID)
    record = {
        **RECORD,
        "bindings": {t: {"entity_id": one[o]} for t, o in ups_apc.POINTS.items()},
    }
    _info, sections = equipment_sections(hass, record, template)
    found = {e for e, _label in sections["actions"]}
    assert found == {one["button.refresh"], "input_button.east_plant_apc_reset"}

    urls = [f"/x/{n}.js" for n in ("button-card", "card-mod", "layout-card", "apexcharts-card")]
    hass.data["lovelace"] = SimpleNamespace(
        resources=SimpleNamespace(loaded=True, async_items=lambda: [{"url": u} for u in urls])
    )
    view, about = await ups.dashboard_view(hass, record, True)
    text = json.dumps(view)
    assert about == {"kind": "apc", "settings": True, "allowed": True}
    assert one["sensor.utility_voltage_1"] in text
    assert not any(e in text for e in two.values())
