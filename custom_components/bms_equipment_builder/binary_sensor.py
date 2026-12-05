"""Per-equipment problem flag (warning or critical live findings)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import EquipmentEntity, setup_platform


class ProblemSensor(EquipmentEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, equipment_id):
        super().__init__(coordinator, equipment_id, "problem")

    @property
    def is_on(self):
        s = self.status
        return None if not s else bool(s["counts"]["critical"] or s["counts"]["warning"])

    @property
    def extra_state_attributes(self):
        s = self.status
        if not s:
            return None
        return {
            "findings": [
                f["title"] for f in s["findings"] if f["severity"] in ("critical", "warning")
            ]
        }


async def async_setup_entry(hass, entry, async_add_entities):
    setup_platform(hass, entry, async_add_entities, (ProblemSensor,))
