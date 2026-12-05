"""Equipment status for native Home Assistant entities and events.

Recomputes each equipment's readiness and live diagnostics when one of its bound entities
changes (debounced) and every minute, so devices, sensors, automations, dashboards and
BAS Wire Sheet can all use the same results. Read-only: nothing is commanded.
"""

from __future__ import annotations

from collections import deque
from datetime import timedelta
import logging
import time

from homeassistant.core import callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .insights import (
    analyze,
    analyze_history,
    history_tags,
    resolve_limits,
    safety_coverage,
)
from .model import readiness, template_by_id

_LOGGER = logging.getLogger(__name__)
EVENT_FINDING = "bms_equipment_builder_finding"
EVENT_FINDING_CLEARED = "bms_equipment_builder_finding_cleared"
SEVERITY_RANK = {"ok": 0, "info": 1, "warning": 2, "critical": 3}
HISTORY_EVERY_S = 15 * 60
RECURRING_WINDOW_S = 24 * 3600
RECURRING_COUNT = 3


async def fetch_history(hass, wanted, now):
    """Recorder history for {entity_id: window_s}: {entity_id: [(timestamp, state)]}.

    Returns {} when the recorder is not loaded, so the history rules simply stay quiet.
    """
    if not wanted or "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance, history

    start = dt_util.utc_from_timestamp(now - max(wanted.values()))
    result = await get_instance(hass).async_add_executor_job(
        lambda: history.get_significant_states(
            hass,
            start,
            entity_ids=list(wanted),
            include_start_time_state=True,
            significant_changes_only=False,
            no_attributes=True,
        )
    )
    return {
        eid: [(st.last_changed.timestamp(), st.state) for st in states]
        for eid, states in result.items()
    }


def equipment_status(record, template, ctx, extra_findings=()):
    """Plain dictionary of everything the entities expose for one equipment."""
    limits = ctx.get("limits") or resolve_limits()
    ready = readiness(
        record, template, ctx["entities"], ctx["states"], ctx["shared"], limits["stale_s"]
    )
    findings = analyze(record, template, ctx["states"], limits) + list(extra_findings)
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
        self._history_findings = {}  # equipment_id -> findings from recorder history
        self.last_refresh_ms = None
        self._history_at = 0.0
        self._appearances = {}  # (equipment_id, rule, title) -> deque of timestamps

    async def _async_update_data(self):
        started = time.perf_counter()
        ctx = self._live_context(self.hass, self.inventory)
        now = time.time()
        active = {}
        for record in self.inventory.items.values():
            if record["archived"]:
                continue
            try:
                active[record["id"]] = (
                    record,
                    template_by_id(self.inventory.catalog, record["template_id"]),
                )
            except ValueError:
                continue
        if now - self._history_at >= HISTORY_EVERY_S:
            await self._refresh_history(active, now)
        data = {
            eid: equipment_status(record, template, ctx, self._history_findings.get(eid, ()))
            for eid, (record, template) in active.items()
        }
        self._announce(data)
        self._add_recurring(data, now)
        self._track_bound_entities()
        self.last_refresh_ms = round((time.perf_counter() - started) * 1000, 3)
        return data

    @callback
    def thresholds_changed(self):
        """Re-run every rule, history included, after the engineer changed thresholds."""
        self._history_at = 0.0
        self.hass.async_create_task(self.async_request_refresh())

    async def _refresh_history(self, active, now):
        self._history_at = now
        wanted, per_equipment = {}, {}
        for eid, (record, template) in active.items():
            tags = history_tags(record, template, self.inventory.limits)
            per_equipment[eid] = {tag: record["bindings"][tag]["entity_id"] for tag in tags}
            for tag, window in tags.items():
                entity = record["bindings"][tag]["entity_id"]
                wanted[entity] = max(window, wanted.get(entity, 0))
        try:
            raw = await fetch_history(self.hass, wanted, now)
        except Exception:  # recorder busy or unavailable: keep the last result
            _LOGGER.debug("History unavailable for diagnostics", exc_info=True)
            return
        findings = {}
        for eid, tags in per_equipment.items():
            series = {tag: raw[entity] for tag, entity in tags.items() if entity in raw}
            record, template = active[eid]
            findings[eid] = analyze_history(record, template, series, now, self.inventory.limits)
        self._history_findings = findings

    @callback
    def _add_recurring(self, data, now):
        """Mark findings that keep coming back (3+ appearances in 24 hours)."""
        for eid, status in data.items():
            for f in list(status["findings"]):
                key = (eid, f["rule"], f["title"])
                seen = self._appearances.get(key)
                if not seen or len(seen) < RECURRING_COUNT:
                    continue
                status["findings"].append(
                    {
                        "rule": "recurring",
                        "severity": "info",
                        "title": f"Recurring: {f['title']}",
                        "detail": f"Appeared {len(seen)} times in the last 24 hours.",
                        "points": f["points"],
                    }
                )
                status["counts"]["info"] += 1

    @callback
    def _announce(self, data):
        """Fire events for findings that appeared or cleared since the last update."""
        for equipment_id, status in data.items():
            current = {(f["rule"], f["title"]): f for f in status["findings"]}
            previous = self._known.get(equipment_id)
            if previous is not None:
                for key in current.keys() - previous:
                    f = current[key]
                    seen = self._appearances.setdefault((equipment_id, *key), deque())
                    seen.append(time.time())
                    while seen and seen[0] < time.time() - RECURRING_WINDOW_S:
                        seen.popleft()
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
        _, active_bindings = self.inventory.binding_index()
        if self._tracked == active_bindings.keys():
            return
        wanted = frozenset(active_bindings)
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
