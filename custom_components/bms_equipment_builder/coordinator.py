"""Equipment status for native Home Assistant entities and events.

Recomputes each equipment's readiness and live diagnostics when one of its bound entities
changes (debounced) and every minute, so devices, sensors, automations, dashboards and
BAS Wire Sheet can all use the same results. Read-only: nothing is commanded.
"""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .insights import analyze, safety_coverage
from .model import readiness, template_by_id

_LOGGER = logging.getLogger(__name__)
EVENT_FINDING = "bms_equipment_builder_finding"
EVENT_FINDING_CLEARED = "bms_equipment_builder_finding_cleared"
SEVERITY_RANK = {"ok": 0, "info": 1, "warning": 2, "critical": 3}


def equipment_status(record, template, ctx):
    """Plain dictionary of everything the entities expose for one equipment."""
    ready = readiness(record, template, ctx["entities"], ctx["states"], ctx["shared"])
    findings = analyze(record, template, ctx["states"])
    safety = safety_coverage(record, template)
    worst = "ok"
    for finding in findings:
        if SEVERITY_RANK[finding["severity"]] > SEVERITY_RANK[worst]:
            worst = finding["severity"]
    total = ready["total"] or 1
    return {
        "name": record["name"],
        "template": template["name"],
        "location": record.get("location", ""),
        "health": worst,
        "findings": findings,
        "counts": {
            s: sum(1 for f in findings if f["severity"] == s)
            for s in ("critical", "warning", "info")
        },
        "mapped": ready["mapped"],
        "total": ready["total"],
        "mapping_coverage": round(100 * ready["mapped"] / total, 1),
        "units_verified": sum(1 for b in record["bindings"].values() if b.get("unit_verified")),
        "points_online": ready["health"]["online"],
        "points_offline": ready["health"]["offline"],
        "points_stale": ready["health"]["stale"],
        "safety_total": safety["total"],
        "safety_mapped": safety["mapped"],
        "safety_missing": safety["missing"],
        "safety_coverage": round(100 * safety["mapped"] / safety["total"], 1)
        if safety["total"]
        else None,
    }


class BuilderCoordinator(DataUpdateCoordinator):
    """Status of every active equipment, keyed by equipment ID."""

    def __init__(self, hass, entry, inventory, live_context):
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="BMS Equipment Builder",
            update_interval=timedelta(seconds=60),
            request_refresh_debouncer=Debouncer(hass, _LOGGER, cooldown=5, immediate=False),
        )
        self.inventory = inventory
        self._live_context = live_context
        self._unsub_states = None
        self._tracked = frozenset()
        self._known = {}  # equipment_id -> {(rule, title)} already announced

    async def _async_update_data(self):
        ctx = self._live_context(self.hass, self.inventory)
        data = {}
        for record in self.inventory.items.values():
            if record["archived"]:
                continue
            try:
                template = template_by_id(self.inventory.catalog, record["template_id"])
            except ValueError:
                continue
            data[record["id"]] = equipment_status(record, template, ctx)
        self._announce(data)
        self._track_bound_entities()
        return data

    @callback
    def _announce(self, data):
        """Fire events for findings that appeared or cleared since the last update."""
        for equipment_id, status in data.items():
            current = {(f["rule"], f["title"]): f for f in status["findings"]}
            previous = self._known.get(equipment_id)
            if previous is not None:
                for key in current.keys() - previous:
                    f = current[key]
                    self.hass.bus.async_fire(
                        EVENT_FINDING,
                        {
                            "equipment_id": equipment_id,
                            "equipment_name": status["name"],
                            "rule": f["rule"],
                            "severity": f["severity"],
                            "title": f["title"],
                            "detail": f["detail"],
                            "points": f["points"],
                        },
                    )
                for rule, title in previous - current.keys():
                    self.hass.bus.async_fire(
                        EVENT_FINDING_CLEARED,
                        {"equipment_id": equipment_id, "rule": rule, "title": title},
                    )
            self._known[equipment_id] = set(current)
        for gone in set(self._known) - set(data):
            del self._known[gone]

    @callback
    def _track_bound_entities(self):
        wanted = frozenset(
            b["entity_id"]
            for r in self.inventory.items.values()
            if not r["archived"]
            for b in r["bindings"].values()
            if b.get("entity_id")
        )
        if wanted == self._tracked:
            return
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        self._tracked = wanted
        if wanted:
            self._unsub_states = async_track_state_change_event(
                self.hass, list(wanted), self._state_changed
            )

    @callback
    def _state_changed(self, _event):
        self.hass.async_create_task(self.async_request_refresh())

    @callback
    def async_shutdown_tracking(self):
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        self._tracked = frozenset()
