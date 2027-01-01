"""1.6.0: native devices, entities and events, with the integration fully set up."""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.bms_equipment_builder import DOMAIN


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Let Home Assistant load integrations from custom_components/."""
    return


HX = {
    "id": "hx_9",
    "name": "HX-9",
    "template_id": "hx_leadlag",
    "location": "Boiler Room",
    "bindings": {
        "SWT": {"entity_id": "sensor.hx9_swt"},
        "RWT": {"entity_id": "sensor.hx9_rwt"},
    },
}


async def setup(hass, hass_storage, items=None):
    if items:
        hass_storage[f"{DOMAIN}.inventory"] = {
            "version": 1,
            "key": f"{DOMAIN}.inventory",
            "data": {"items": items},
        }
    hass.config.components.update({"frontend", "panel_custom", "websocket_api", "http"})
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    hass.data["frontend_extra_module_url"] = set()
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="BMS Equipment Builder")
    entry.add_to_hass(hass)
    with (
        patch("homeassistant.components.panel_custom.async_register_panel", AsyncMock()),
        patch("homeassistant.components.frontend.async_remove_panel"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    # the drawing cards of generated dashboards load with the integration
    assert any("/pid-cards.js?v=" in url for url in hass.data["frontend_extra_module_url"])
    return entry


def stored(record, revision=1):
    now = "2026-12-05T00:00:00+00:00"
    return {**record, "revision": revision, "created": now, "updated": now}


async def test_devices_entities_and_events(hass, hass_storage):
    hass.states.async_set("sensor.hx9_swt", "150", {"unit_of_measurement": "°F"})
    hass.states.async_set("sensor.hx9_rwt", "130", {"unit_of_measurement": "°F"})
    entry = await setup(hass, hass_storage, {"hx_9": stored(HX)})

    [device] = dr.async_get(hass).async_get_devices(identifiers={(DOMAIN, "hx_9")})
    assert device.name == "HX-9" and device.model == "HX · Lead/Lag Pumps"
    entities = {
        e.translation_key: e.entity_id
        for e in er.async_entries_for_device(er.async_get(hass), device.id)
    }
    assert set(entities) == {"health", "mapping_coverage", "safety_coverage", "findings", "problem"}

    assert hass.states.get(entities["health"]).state == "ok"
    assert hass.states.get(entities["problem"]).state == "off"
    coverage = hass.states.get(entities["mapping_coverage"])
    assert coverage.state == "13.3" and coverage.attributes["mapped"] == 2
    assert hass.states.get(entities["safety_coverage"]).attributes["missing"] == ["HIGH_TEMP_TRIP"]

    events = []
    hass.bus.async_listen("bms_equipment_builder_finding", events.append)
    cleared = []
    hass.bus.async_listen("bms_equipment_builder_finding_cleared", cleared.append)

    # A bound point goes implausible: entities and an event follow (debounced refresh).
    hass.states.async_set("sensor.hx9_swt", "-40", {"unit_of_measurement": "°F"})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
    await hass.async_block_till_done()
    assert hass.states.get(entities["health"]).state == "warning"
    assert hass.states.get(entities["problem"]).state == "on"
    assert hass.states.get(entities["findings"]).state == "1"
    assert [e.data["rule"] for e in events] == ["sensor_implausible"]
    assert events[0].data["equipment_name"] == "HX-9"

    hass.states.async_set("sensor.hx9_swt", "151", {"unit_of_measurement": "°F"})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
    await hass.async_block_till_done()
    assert hass.states.get(entities["problem"]).state == "off"
    assert [e.data["rule"] for e in cleared] == ["sensor_implausible"]

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_new_and_archived_equipment_follow_inventory(hass, hass_storage):
    entry = await setup(hass, hass_storage)
    inventory = hass.data[DOMAIN]["inventory"]
    registry = dr.async_get(hass)

    def assert_entities():
        [device] = registry.async_get_devices(identifiers={(DOMAIN, "hx_9")})
        entities = er.async_entries_for_device(er.async_get(hass), device.id)
        assert {e.translation_key for e in entities} == {
            "health",
            "mapping_coverage",
            "safety_coverage",
            "findings",
            "problem",
        }
        assert len(entities) == 5
        assert all(hass.states.get(e.entity_id) is not None for e in entities)
        return [e.entity_id for e in entities]

    async def refresh(seconds):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done()

    saved = await inventory.save(HX, 0)
    inventory.remember(saved, "test")
    await refresh(10)
    entity_ids = assert_entities()

    await inventory.save({**HX, "archived": True}, 1)
    await refresh(20)
    assert not registry.async_get_devices(identifiers={(DOMAIN, "hx_9")})
    assert all(hass.states.get(eid) is None for eid in entity_ids)

    await inventory.save(inventory.snapshot("hx_9", 1), 2)
    await refresh(30)
    assert_entities()

    await inventory.save({**HX, "archived": True}, 3)
    await refresh(40)
    await inventory.delete("hx_9", 4)
    await refresh(50)
    assert not registry.async_get_devices(identifiers={(DOMAIN, "hx_9")})

    # This is the same snapshot/save path used by the restore_revision websocket
    # handler when a deleted record no longer exists (expected_revision=0).
    await inventory.save(inventory.snapshot("hx_9", 1), 0)
    await refresh(60)
    assert_entities()

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_history_findings_and_recurring(hass, hass_storage):
    import time as _time

    record = {
        "id": "hx_9",
        "name": "HX-9",
        "template_id": "hx_leadlag",
        "bindings": {
            "SWT": {"entity_id": "sensor.hx9_swt"},
            "PUMP_A_PROOF": {"entity_id": "binary_sensor.hx9_p1"},
        },
    }
    hass.states.async_set("sensor.hx9_swt", "150", {"unit_of_measurement": "°F"})
    hass.states.async_set("binary_sensor.hx9_p1", "on")
    now = _time.time()
    cycling = [(now - 3300 + i * 240, "on" if i % 2 else "off") for i in range(14)]
    with patch(
        "custom_components.bms_equipment_builder.coordinator.fetch_history",
        AsyncMock(return_value={"binary_sensor.hx9_p1": cycling}),
    ):
        entry = await setup(hass, hass_storage, {"hx_9": stored(record)})
    health = hass.states.get("sensor.hx_9_health")
    assert health.state == "warning"
    assert [f["title"] for f in health.attributes["findings"]] == ["Pump A short cycling"]

    # The same live finding appearing three times is flagged as recurring.
    for i in range(3):
        hass.states.async_set("sensor.hx9_swt", "-40", {"unit_of_measurement": "°F"})
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10 + i * 20))
        await hass.async_block_till_done()
        hass.states.async_set("sensor.hx9_swt", "150", {"unit_of_measurement": "°F"})
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20 + i * 20))
        await hass.async_block_till_done()
    hass.states.async_set("sensor.hx9_swt", "-40", {"unit_of_measurement": "°F"})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=90))
    await hass.async_block_till_done()
    titles = [f["title"] for f in hass.states.get("sensor.hx_9_health").attributes["findings"]]
    assert "Recurring: Supply water temperature reads -40 °F" in titles

    assert await hass.config_entries.async_unload(entry.entry_id)
