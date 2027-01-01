"""UPS template: ESPHome code for a new ESP32-S3, and the operator page of the finished UPS."""

import json

import pytest

from custom_components.bms_equipment_builder import pid, ups
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import template_by_id

WIFI = """esphome:
  name: ups-ahu411
  friendly_name: UPS AHU411

esp32:
  variant: esp32s3
  framework:
    type: esp-idf

logger:

api:
  encryption:
    key: "c2VjcmV0LWtleS1ub3QtcmVhbA=="

ota:
  - platform: esphome
    password: "ota-pass"

wifi:
  ssid: !secret wifi_ssid
  password: "wifi-pass"
  ap:
    password: "ap-pass"

captive_portal:
"""
SECRETS = ("c2VjcmV0", "ota-pass", "wifi-pass", "ap-pass")


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "ups-ahu411.yaml").write_text(WIFI)
    (tmp_path / "secrets.yaml").write_text("wifi_ssid: x\n")
    (tmp_path / "ahu503.yaml").write_text(WIFI.replace("ups-ahu411", "ahu503") + "\nsensor:\n")
    return tmp_path


def test_only_an_empty_s3_is_offered(folder):
    devices = {d["file"]: d for d in ups.list_devices(folder)}
    assert set(devices) == {"ups-ahu411.yaml", "ahu503.yaml"}
    assert devices["ups-ahu411.yaml"]["state"] == "ready"
    assert devices["ups-ahu411.yaml"]["label"] == "UPS AHU411"
    assert devices["ahu503.yaml"]["state"] == "blocked"
    with pytest.raises(ValueError, match="own program"):
        ups.plan(folder, "ahu503.yaml", "keep")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (("esp32s3", "esp32"), "not an ESP32-S3"),
        (("esp-idf", "arduino"), "Arduino"),
        (("captive_portal:", "packages: !include other.yaml"), "packages"),
        (("captive_portal:", "wifi:"), "two 'wifi:'"),
    ],
)
def test_unsuitable_devices_say_why(change, reason):
    info = ups.inspect("x.yaml", WIFI.replace(*change))
    assert info["state"] == "blocked" and reason in info["reason"]


def test_keep_network_only_adds_the_include():
    new = ups.generate("x.yaml", WIFI)
    assert new.startswith(WIFI.rstrip("\n"))
    assert new.endswith("packages:\n  bms_ups: !include bms_builder/solahd_sdu500.yaml\n")
    assert ups.inspect("x.yaml", new)["state"] == "installed"
    assert ups.generate("x.yaml", new) == new


def test_ethernet_replaces_the_wifi():
    new = ups.generate("x.yaml", WIFI, "waveshare_eth")
    found = ups.blocks(new)
    assert "wifi" not in found and "captive_portal" not in found
    assert "# wifi:" in new and "waveshare_esp32_s3_eth.yaml" in new
    assert ups.inspect("x.yaml", new)["network"] == "ethernet"


def test_existing_packages_are_extended():
    new = ups.generate("x.yaml", WIFI + "packages:\n    base: !include base.yaml\n")
    assert new.count("packages:") == 1
    assert "    bms_ups: !include" in new and "    base: !include base.yaml" in new


@pytest.mark.parametrize("network", ["keep", "waveshare_eth"])
def test_preview_hides_every_secret(folder, network):
    p = ups.plan(folder, "ups-ahu411.yaml", network)
    shown = ups.diff(p["before"], p["after"])
    assert shown and not any(s in shown for s in SECRETS)
    assert "hunter2" not in ups.redact("wifi: {ssid: a, password: hunter2}")


def test_apply_backs_up_and_refuses_a_changed_file(folder):
    path = folder / "ups-ahu411.yaml"
    p = ups.plan(folder, path.name, "keep")
    path.write_text(WIFI + "# edited\n")
    with pytest.raises(ValueError, match="changed after the preview"):
        ups.apply(folder, path.name, "keep", p["token"])
    assert path.read_text() == WIFI + "# edited\n"

    p = ups.plan(folder, path.name, "keep")
    saved = ups.apply(folder, path.name, "keep", p["token"])
    assert [(folder / s).read_text() for s in saved] == [WIFI + "# edited\n"]
    assert (folder / "bms_builder" / ups.FIRMWARE).is_file()
    again = ups.plan(folder, path.name, "keep")
    assert again["before"] == again["after"] and not again["shared"]


def test_a_firmware_update_names_the_other_units(folder):
    p = ups.plan(folder, "ups-ahu411.yaml", "keep")
    ups.apply(folder, "ups-ahu411.yaml", "keep", p["token"])
    (folder / "bms_builder" / ups.FIRMWARE).write_text("old\n")
    (folder / "ups2.yaml").write_text(WIFI.replace("ups-ahu411", "ups2"))
    assert ups.plan(folder, "ups2.yaml", "keep")["others"] == ["ups-ahu411"]


@pytest.mark.parametrize("name", ["../x.yaml", "secrets.yaml", "a/b.yaml", "x.txt", "none.yaml"])
def test_only_device_files_are_read(folder, name):
    with pytest.raises(ValueError):
        ups.plan(folder, name, "keep")


def test_shared_files_have_no_secret_or_site_data():
    for path in (ups.ROOT / "esphome").iterdir():
        text = path.read_text()
        assert "!secret" not in text and "web_server" not in text
        assert "password" not in text.lower() and "ahu" not in text.lower()
    page = ups.load_page().lower()
    assert not any(x in page for x in ("ahu", "boiler", "hassio", "ups412"))


OBJECTS = {n: n.replace(".", ".attic_ups_7_") for n in ups.needed(ups.load_page())}
RECORD = {"name": "UPS-AHU411", "location": "Room `${1}` <b>", "template_id": ups.TEMPLATE_ID}


def test_page_uses_only_the_entities_of_this_unit():
    view = ups.page_view(RECORD, OBJECTS, True, ups.load_page())
    text = json.dumps(view, ensure_ascii=False)
    assert "@@" not in text and "@MAP@" not in text and "@NAME@" not in text
    assert "UPS-AHU411" in text and ">AHU411</text>" in text
    assert "${1}" not in text and "<b>" not in text.split("USB HID")[0][-60:]
    assert "button.attic_ups_7_apply_armed_configuration" in text
    assert "number.attic_ups_7_staged_low_transfer_voltage" in text


def test_page_without_controls_when_they_are_off():
    text = json.dumps(ups.page_view(RECORD, OBJECTS, False, ups.load_page()))
    assert not any(f'"{d}.attic' in text for d in ("button", "number", "select"))
    assert "sensor.attic_ups_7_low_transfer_voltage" in text


def test_no_page_when_entities_are_missing():
    objects = {k: v for k, v in OBJECTS.items() if k != "sensor.input_voltage"}
    assert ups.page_view(RECORD, objects, True, ups.load_page()) is None


def test_template_points_match_the_firmware():
    template = template_by_id(load_catalog(), ups.TEMPLATE_ID)
    assert [p["tag"] for p in template["points"]] == list(ups.POINTS)
    firmware = (ups.ROOT / "esphome" / ups.FIRMWARE).read_text()
    from homeassistant.util import slugify
    import re

    names = {slugify(n) for n in re.findall(r'name: "([^"]+)"', firmware)}
    assert {n.split(".")[1] for n in ups.needed(ups.load_page())} <= names
    assert {n.split(".")[1] for n in ups.POINTS.values()} <= names
    assert pid.render({"name": "U", "bindings": {}}, template)["svg"]


async def test_from_the_esphome_device_to_the_page(hass, hass_ws_client, tmp_path):
    """The whole way in a real Home Assistant: list, preview, add, connect, save and page."""
    from types import SimpleNamespace

    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.bms_equipment_builder import DOMAIN, Inventory

    hass.config.config_dir = str(tmp_path)
    (tmp_path / "esphome").mkdir()
    (tmp_path / "esphome" / "new.yaml").write_text(WIFI)
    assert await async_setup_component(hass, "websocket_api", {})
    from homeassistant.components import websocket_api

    from custom_components.bms_equipment_builder import ws_dashboard_preview

    inv = Inventory(hass, load_catalog())
    await inv.load()
    inv.options = {"settings_views": True}
    hass.data[DOMAIN] = {"inventory": inv, "catalog": inv.catalog, "active": True}
    for command in (*ups.COMMANDS, ws_dashboard_preview):
        websocket_api.async_register_command(hass, command)
    client = await hass_ws_client(hass)

    async def call(kind, **args):
        await client.send_json_auto_id({"type": f"{DOMAIN}/{kind}", **args})
        answer = await client.receive_json()
        assert answer["success"], answer
        return answer["result"]

    device = (await call("ups_devices"))["devices"][0]
    assert (device["state"], device["live"]) == ("ready", False)
    seen = await call("ups_code_preview", file="new.yaml")
    assert not any(s in json.dumps(seen) for s in SECRETS)
    await call("ups_code_apply", file="new.yaml", token=seen["token"])
    assert (await call("ups_devices"))["devices"][0]["state"] == "installed"

    # the firmware is installed and Home Assistant adds the device, with a renamed entity
    entry = MockConfigEntry(domain="esphome", data={"device_name": "ups-ahu411"})
    entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("esphome", "1")}
    )
    registry = er.async_get(hass)
    for name in ups.needed(ups.load_page()):
        domain, key = name.split(".")
        registry.async_get_or_create(
            domain,
            "esphome",
            name,
            config_entry=entry,
            device_id=dev.id,
            original_name=key.replace("_", " ").title(),
            suggested_object_id="renamed_volts" if key == "input_voltage" else "attic_" + key,
        )
    device = (await call("ups_devices"))["devices"][0]
    assert device["live"] and device["bindings"]["INPUT_V"] == "sensor.renamed_volts"

    record = {
        "schema_version": 1,
        "project": "HA-BMS",
        "id": "ups_ahu411",
        "name": "UPS-AHU411",
        "template_id": ups.TEMPLATE_ID,
        "location": "Attic",
        "lifecycle": "existing",
        "protocol": "esphome",
        "bindings": {
            t: {"protocol": "esphome", "entity_id": e, "settings": {}}
            for t, e in device["bindings"].items()
        },
    }
    await inv.save(record, 0)
    urls = [f"/x/{n}.js" for n in ("button-card", "card-mod", "layout-card", "apexcharts-card")]
    items = [{"url": u} for u in urls]
    hass.data["lovelace"] = SimpleNamespace(
        resources=SimpleNamespace(loaded=True, async_items=lambda: items), dashboards={}
    )
    page = await call("dashboard_preview", equipment_id="ups_ahu411")
    assert page["ups_page"] == {"settings": True}
    assert "sensor.renamed_volts" in json.dumps(page["config"])
    items.pop()  # a community card is missing: the standard page is used instead
    page = await call("dashboard_preview", equipment_id="ups_ahu411")
    assert page["ups_page"] is None and page["config"]["views"][0]["cards"]


def test_page_never_writes_a_fixed_temperature_unit():
    assert "°C" not in ups.load_page()
    text = json.dumps(ups.page_view(RECORD, OBJECTS, True, ups.load_page()), ensure_ascii=False)
    assert "°F" in text and "@TEMP_UNIT@" not in text
    metric = ups.page_view(RECORD, OBJECTS, True, ups.load_page(), "°C")
    assert "°F" not in json.dumps(metric, ensure_ascii=False)
