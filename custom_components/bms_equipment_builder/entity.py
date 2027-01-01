"""Shared base: one Home Assistant device per equipment record."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SIGNAL_INVENTORY

MANUFACTURER = "BMS Equipment Builder"


class EquipmentEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, equipment_id, key):
        super().__init__(coordinator)
        self.equipment_id = equipment_id
        self._attr_unique_id = f"{equipment_id}_{key}"
        self._attr_translation_key = key
        status = coordinator.data.get(equipment_id, {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, equipment_id)},
            name=status.get("name", equipment_id),
            manufacturer=MANUFACTURER,
            model=status.get("template"),
            suggested_area=status.get("location") or None,
        )

    @property
    def status(self):
        return self.coordinator.data.get(self.equipment_id)

    @property
    def available(self):
        return super().available and self.status is not None


def setup_platform(hass, entry, async_add_entities, factories):
    """Add entities for every active equipment, now and whenever the inventory changes."""
    coordinator = hass.data[DOMAIN]["coordinator"]
    added = set()

    @callback
    def add_new():
        # The coordinator excludes archived/deleted records; let restored IDs be added again.
        added.intersection_update(coordinator.data)
        new = [eid for eid in coordinator.data if eid not in added]
        if not new:
            return
        added.update(new)
        async_add_entities([factory(coordinator, eid) for eid in new for factory in factories])

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_INVENTORY, add_new))
