"""Single instance setup, plus options for the engineer-adjustable diagnostic thresholds."""

import re

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
import voluptuous as vol

from .insights import OPTIONS
from .isometric import VIEWS

UNITS = {
    "stale_minutes": "min",
    "frozen_hours": "h",
    "settle_minutes": "min",
    "warmup_minutes": "min",
    "oscillation_window_minutes": "min",
    "oscillation_swing_pct": "%",
    "hx_capacity_band_f": "°F",
    "hx_overheat_band_f": "°F",
}


STYLES = ("auto", "native", "enhanced")


class EquipmentBuilderConfigFlow(config_entries.ConfigFlow, domain="bms_equipment_builder"):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id("bms_equipment_builder")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="BMS Equipment Builder", data={})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ThresholdsOptionsFlow()


def thresholds_schema(current):
    fields = {}
    for key, (default, low, high, _factor, _name) in OPTIONS.items():
        value = current.get(key, default)
        if not isinstance(value, (int, float)) or not low <= value <= high:
            value = default
        config = {"min": low, "max": high, "step": 1, "mode": selector.NumberSelectorMode.BOX}
        if key in UNITS:
            config["unit_of_measurement"] = UNITS[key]
        fields[vol.Required(key, default=value)] = selector.NumberSelector(
            selector.NumberSelectorConfig(**config)
        )
    fields[vol.Required("settings_views", default=bool(current.get("settings_views", False)))] = (
        selector.BooleanSelector()
    )
    fields[vol.Optional("locked_equipment", default=str(current.get("locked_equipment", "")))] = (
        selector.TextSelector(selector.TextSelectorConfig(multiline=False))
    )
    fields[vol.Optional("grafana_panel", default=str(current.get("grafana_panel", "")))] = (
        selector.TextSelector(selector.TextSelectorConfig(multiline=False))
    )
    fields[
        vol.Required("original_view_link", default=bool(current.get("original_view_link", True)))
    ] = selector.BooleanSelector()
    style = current.get("dashboard_style", "auto")
    fields[vol.Required("dashboard_style", default=style if style in STYLES else "auto")] = (
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(STYLES), mode=selector.SelectSelectorMode.DROPDOWN
            )
        )
    )
    drawing = current.get("pid_views", "both")
    fields[vol.Required("pid_views", default=drawing if drawing in VIEWS else "both")] = (
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(VIEWS),
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key="pid_views",
            )
        )
    )
    return vol.Schema(fields)


class ThresholdsOptionsFlow(config_entries.OptionsFlow):
    """Diagnostic thresholds, plus the opt-in Settings tab of generated dashboards."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            data = {key: int(value) for key, value in user_input.items() if key in OPTIONS}
            data["settings_views"] = bool(user_input.get("settings_views", False))
            data["locked_equipment"] = str(user_input.get("locked_equipment", "")).strip()[:500]
            panel = str(user_input.get("grafana_panel", "")).strip().strip("/")[:120]
            data["grafana_panel"] = panel if re.fullmatch(r"[a-z0-9_-]*", panel) else ""
            data["original_view_link"] = bool(user_input.get("original_view_link", True))
            style = user_input.get("dashboard_style", "auto")
            data["dashboard_style"] = style if style in STYLES else "auto"
            drawing = user_input.get("pid_views", "both")
            data["pid_views"] = drawing if drawing in VIEWS else "both"
            return self.async_create_entry(data=data)
        return self.async_show_form(
            step_id="init", data_schema=thresholds_schema(dict(self.config_entry.options))
        )
