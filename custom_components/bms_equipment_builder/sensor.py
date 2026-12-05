"""Per-equipment status sensors: health, mapping coverage, safety coverage, findings."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory

from .entity import EquipmentEntity, setup_platform

HEALTH_STATES = ["ok", "info", "warning", "critical"]


class HealthSensor(EquipmentEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = HEALTH_STATES

    def __init__(self, coordinator, equipment_id):
        super().__init__(coordinator, equipment_id, "health")

    @property
    def native_value(self):
        return self.status["health"] if self.status else None

    @property
    def extra_state_attributes(self):
        s = self.status
        if not s:
            return None
        return {
            "critical": s["counts"]["critical"],
            "warnings": s["counts"]["warning"],
            "info": s["counts"]["info"],
            "findings": [
                {"severity": f["severity"], "title": f["title"], "points": f["points"]}
                for f in s["findings"]
            ],
            "points_online": s["points_online"],
            "points_offline": s["points_offline"],
            "points_stale": s["points_stale"],
        }


class MappingCoverageSensor(EquipmentEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator, equipment_id):
        super().__init__(coordinator, equipment_id, "mapping_coverage")

    @property
    def native_value(self):
        return self.status["mapping_coverage"] if self.status else None

    @property
    def extra_state_attributes(self):
        s = self.status
        if not s:
            return None
        return {"mapped": s["mapped"], "total": s["total"], "units_verified": s["units_verified"]}


class SafetyCoverageSensor(EquipmentEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator, equipment_id):
        super().__init__(coordinator, equipment_id, "safety_coverage")

    @property
    def native_value(self):
        return self.status["safety_coverage"] if self.status else None

    @property
    def extra_state_attributes(self):
        s = self.status
        if not s:
            return None
        return {
            "mapped": s["safety_mapped"],
            "total": s["safety_total"],
            "missing": s["safety_missing"],
        }


class FindingsSensor(EquipmentEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, equipment_id):
        super().__init__(coordinator, equipment_id, "findings")

    @property
    def native_value(self):
        return len(self.status["findings"]) if self.status else None


async def async_setup_entry(hass, entry, async_add_entities):
    setup_platform(
        hass,
        entry,
        async_add_entities,
        (HealthSensor, MappingCoverageSensor, SafetyCoverageSensor, FindingsSensor),
    )
