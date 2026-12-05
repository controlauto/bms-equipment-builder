"""Single instance setup for the BMS equipment library."""

from homeassistant import config_entries


class EquipmentBuilderConfigFlow(config_entries.ConfigFlow, domain="bms_equipment_builder"):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id("bms_equipment_builder")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="BMS Equipment Builder", data={})
