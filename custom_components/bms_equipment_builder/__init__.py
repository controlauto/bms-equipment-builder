"""Admin-only equipment engineering panel for building automation systems."""

from __future__ import annotations

import asyncio
import re
import copy
import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .catalog import VERSION, load_catalog
from . import overrides
from .const import PLATFORMS, SIGNAL_INVENTORY
from .coordinator import BuilderCoordinator, equipment_status
from .insights import analyze, resolve_limits, safety_coverage, summarize
from .model import (
    clean_record,
    clone_record,
    export_bundle,
    import_equipment,
    points_schedule,
    readiness,
    simulation_sheet,
    template_by_id,
    utc_now,
)
from . import admin, ups, views
from .systems import clean_system, composition
from .wizard import monitoring_sheet, suggestions, template_sheet

DOMAIN = "bms_equipment_builder"
PANEL = "bms-equipment-builder"
STATIC_URL = "/bms_equipment_builder_static"
CARDS_URL = f"{STATIC_URL}/pid-cards.js?v={VERSION}"
_LOGGER = logging.getLogger(__name__)
MAX_EQUIPMENT = 500
AUDIT_MAX = 200
ISSUE_QUARANTINE = "quarantined_equipment"
BACKUP_SCHEMA = "bms-equipment-inventory/1"
HISTORY_MAX = 10


class Inventory:
    def __init__(self, hass, catalog):
        self.hass = hass
        self.store = Store(hass, 1, f"{DOMAIN}.inventory")
        # Separate store: inventory records keep their 1.2.0 shape, so a rollback still loads.
        self.audit_store = Store(hass, 1, f"{DOMAIN}.audit")
        self.history_store = Store(hass, 1, f"{DOMAIN}.history")
        # Systems live apart from equipment records, which keep their schema and revisions.
        self.systems_store = Store(hass, 1, f"{DOMAIN}.systems")
        self.systems = {}
        self.catalog = catalog
        self.items = {}
        self._indexed_items = None
        self._bound_ids = frozenset()
        self._active_bindings = {}
        self.quarantine = {}
        self.quarantine_reasons = {}
        self.audit = []
        self.history = {}
        self.listeners = []
        self.limits = resolve_limits()
        self.options = {}
        self.lock = asyncio.Lock()

    @callback
    def changed(self):
        """Notify listeners (native entities) after any inventory write."""
        for listener in list(self.listeners):
            listener()

    async def load_audit(self):
        data = await self.audit_store.async_load()
        events = data.get("events") if isinstance(data, dict) else None
        if isinstance(events, list):
            self.audit = [e for e in events if isinstance(e, dict)][-AUDIT_MAX:]

    @callback
    def record_event(self, action, equipment_id, user, revision=None):
        """Append an activity event; persisted with a short delay, never blocking a save."""
        event = {
            "time": utc_now(),
            "action": action,
            "equipment_id": equipment_id,
            "revision": revision,
            "user": user,
        }
        self.audit = [*self.audit, event][-AUDIT_MAX:]
        _LOGGER.info("Equipment %r %s by %s", equipment_id, action, user)
        self.audit_store.async_delay_save(lambda: {"events": self.audit}, 2)

    @callback
    def sync_repair(self):
        """Raise or clear the Repairs warning that lists quarantined records."""
        if not self.quarantine:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_QUARANTINE)
            return
        ids = sorted(self.quarantine)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_QUARANTINE,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_QUARANTINE,
            translation_placeholders={
                "count": str(len(ids)),
                "ids": ", ".join(ids[:10]) + (" …" if len(ids) > 10 else ""),
            },
        )

    async def load_history(self):
        data = await self.history_store.async_load()
        if isinstance(data, dict) and isinstance(data.get("equipment"), dict):
            self.history = {
                key: [e for e in entries if isinstance(e, dict) and "record" in e][-HISTORY_MAX:]
                for key, entries in data["equipment"].items()
                if isinstance(entries, list)
            }
        # Baseline: every record has at least its current revision on file.
        for key, record in self.items.items():
            if not any(e.get("revision") == record["revision"] for e in self.history.get(key, [])):
                self.remember(record, "baseline")

    @callback
    def remember(self, record, user):
        """Keep a snapshot of a saved revision (last HISTORY_MAX per equipment)."""
        entry = {"revision": record["revision"], "saved": record["updated"], "user": user}
        entries = [
            e for e in self.history.get(record["id"], []) if e["revision"] != entry["revision"]
        ]
        self.history[record["id"]] = [*entries, {**entry, "record": dict(record)}][-HISTORY_MAX:]
        orphans = sorted(
            (k for k in self.history if k not in self.items),
            key=lambda k: self.history[k][-1]["saved"],
        )
        for key in orphans[: max(0, len(self.history) - MAX_EQUIPMENT - 100)]:
            del self.history[key]
        self.history_store.async_delay_save(lambda: {"equipment": self.history}, 2)

    def snapshot(self, equipment_id, revision):
        for entry in self.history.get(equipment_id, []):
            if entry["revision"] == revision:
                return {
                    k: v
                    for k, v in entry["record"].items()
                    if k not in ("revision", "created", "updated")
                }
        raise ValueError("Revision not found in history")

    def backup(self):
        return {
            "schema": BACKUP_SCHEMA,
            "version": VERSION,
            "exported": utc_now(),
            "items": [self.items[key] for key in sorted(self.items)],
            "quarantined": {
                key: {"reason": self.quarantine_reasons.get(key, ""), "raw": raw}
                for key, raw in sorted(self.quarantine.items())
            },
        }

    async def load(self):
        data = await self.store.async_load()
        if data is None:
            return
        if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
            raise ValueError("Invalid equipment inventory; existing storage preserved")
        items, quarantine, reasons = {}, {}, {}
        for key, value in data["items"].items():
            try:
                record = clean_record(value, self.catalog)
                revision = self.revision(value)
                if key != record["id"] or revision is None:
                    raise ValueError("Invalid equipment inventory identity")
                for field in ("created", "updated"):
                    if not isinstance(value[field], str) or not value[field].strip():
                        raise ValueError(f"Invalid {field}")
                items[key] = dict(
                    record, revision=revision, created=value["created"], updated=value["updated"]
                )
            except (ValueError, KeyError, TypeError) as exc:
                quarantine[key] = value
                reasons[key] = _reason(exc)
                _LOGGER.warning("Quarantined equipment %r: %s", key, reasons[key])
        self.items, self.quarantine, self.quarantine_reasons = items, quarantine, reasons

    @staticmethod
    def revision(value):
        revision = value.get("revision") if isinstance(value, dict) else None
        return revision if type(revision) is int and revision >= 1 else None

    async def delete(self, key, expected_revision):
        async with self.lock:
            items, quarantine = self.items.copy(), self.quarantine.copy()
            target = quarantine if key in quarantine else items
            if key not in target:
                raise ValueError("Equipment not found")
            if (
                isinstance(expected_revision, bool)
                or self.revision(target[key]) != expected_revision
            ):
                raise ValueError("Revision conflict. Reload the equipment and try again.")
            if target is items and not items[key]["archived"]:
                raise ValueError("Archive equipment before deleting it")
            del target[key]
            await self.store.async_save({"items": {**items, **quarantine}})
            self.items, self.quarantine = items, quarantine
            self.quarantine_reasons.pop(key, None)
        self.changed()

    async def load_systems(self):
        data = await self.systems_store.async_load()
        if isinstance(data, dict) and isinstance(data.get("systems"), dict):
            self.systems = {
                k: v
                for k, v in data["systems"].items()
                if isinstance(v, dict) and isinstance(v.get("members"), list)
            }

    async def save_system(self, system, expected_revision):
        system = clean_system(system, self.items, self.catalog)
        async with self.lock:
            old = self.systems.get(system["id"])
            if expected_revision != (old["revision"] if old else 0):
                raise ValueError("Revision conflict. Reload the system and try again.")
            system.update(revision=expected_revision + 1, updated=utc_now())
            next_systems = {**self.systems, system["id"]: system}
            await self.systems_store.async_save({"systems": next_systems})
            self.systems = next_systems
        return system

    async def delete_system(self, system_id, expected_revision):
        async with self.lock:
            old = self.systems.get(system_id)
            if old is None or old["revision"] != expected_revision:
                raise ValueError("System not found or changed. Reload and try again.")
            next_systems = {k: v for k, v in self.systems.items() if k != system_id}
            await self.systems_store.async_save({"systems": next_systems})
            self.systems = next_systems

    async def save(self, record, expected_revision, *, duplicate=False):
        record = clean_record(record, self.catalog)
        async with self.lock:
            old = self.items.get(record["id"])
            if record["id"] in self.quarantine or (duplicate and old is not None):
                raise ValueError("Equipment ID already exists")
            if expected_revision != (old["revision"] if old else 0):
                raise ValueError("Revision conflict. Reload the equipment and try again.")
            if old is None and len(self.items) + len(self.quarantine) >= MAX_EQUIPMENT:
                raise ValueError("Equipment inventory limit reached")
            now = utc_now()
            record.update(
                revision=expected_revision + 1, created=old["created"] if old else now, updated=now
            )
            next_items = {**self.items, record["id"]: record}
            await self.store.async_save({"items": {**next_items, **self.quarantine}})
            self.items = next_items
        self.changed()
        return record

    async def import_many(self, records, dry_run=False):
        if not isinstance(records, list) or not 1 <= len(records) <= 100:
            raise ValueError("Import requires 1–100 records")
        normalized = [clean_record(record, self.catalog) for record in records]
        ids = [record["id"] for record in normalized]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate equipment IDs in batch")
        async with self.lock:
            if set(ids) & (self.items.keys() | self.quarantine.keys()):
                raise ValueError("Import would overwrite existing equipment")
            if len(self.items) + len(self.quarantine) + len(ids) > MAX_EQUIPMENT:
                raise ValueError("Equipment inventory limit reached")
            if dry_run:
                return {"count": len(ids), "ids": ids, "saved": False}
            now = utc_now()
            next_items = {
                **self.items,
                **{
                    r["id"]: {**r, "revision": 1, "created": now, "updated": now}
                    for r in normalized
                },
            }
            await self.store.async_save({"items": {**next_items, **self.quarantine}})
            self.items = next_items
        self.changed()
        return {"count": len(ids), "ids": ids, "saved": True}

    def get(self, equipment_id):
        record = self.items.get(equipment_id)
        if record is None:
            raise ValueError("Equipment not found")
        return record

    def binding_index(self):
        """Index record metadata; inventory writes and reloads replace the items mapping."""
        if self._indexed_items is not self.items:
            ids = set()
            shared = {}
            for record in self.items.values():
                for tag, binding in record["bindings"].items():
                    if entity := binding.get("entity_id"):
                        ids.add(entity)
                        if not record["archived"]:
                            shared.setdefault(entity, []).append((record["id"], tag))
            self._bound_ids = frozenset(ids)
            self._active_bindings = shared
            self._indexed_items = self.items
        return self._bound_ids, self._active_bindings

    def summary(self, record, ctx):
        template = template_by_id(self.catalog, record["template_id"])
        return {
            **record,
            "template_name": template["name"],
            "readiness": readiness(
                record,
                template,
                ctx["entities"],
                ctx["states"],
                ctx["shared"],
                ctx["limits"]["stale_s"],
            ),
            "insights": summarize(
                analyze(record, template, ctx["states"], ctx["limits"]),
                safety_coverage(record, template),
            ),
        }


async def async_setup_entry(hass, entry):
    data = hass.data.get(DOMAIN)
    catalog = await hass.async_add_executor_job(load_catalog)
    if data is None:
        inventory = Inventory(hass, catalog)
        await inventory.load()
        await inventory.load_audit()
        await inventory.load_history()
        await inventory.load_systems()
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), False)]
        )
        data = {"inventory": inventory, "catalog": catalog, "active": False}
        hass.data[DOMAIN] = data
        for command in (
            ws_catalog,
            ws_list,
            ws_delete,
            ws_backup,
            ws_activity,
            ws_history,
            ws_restore_revision,
            ws_points_schedule,
            ws_suggest_all,
            ws_patch,
            ws_verify_units,
            ws_report,
            ws_save,
            ws_duplicate,
            ws_export,
            ws_validate,
            ws_simulation_sheet,
            ws_import,
            ws_import_many,
            ws_suggest,
            ws_dashboard_preview,
            ws_template_sheet,
            ws_monitoring_sheet,
            ws_systems,
            ws_system_save,
            ws_system_delete,
            ws_system_preview,
            *admin.COMMANDS,
            *ups.COMMANDS,
        ):
            websocket_api.async_register_command(hass, command)
    else:
        inventory = data["inventory"]
        async with inventory.lock:
            previous = inventory.catalog
            inventory.catalog = catalog
            try:
                await inventory.load()
            except Exception:
                inventory.catalog = previous
                raise
            data["catalog"] = catalog
    inventory.sync_repair()
    inventory.limits = resolve_limits(entry.options)
    inventory.options = dict(entry.options)
    coordinator = BuilderCoordinator(hass, entry, inventory, _live_context)
    await coordinator.async_refresh()
    data["coordinator"] = coordinator

    @callback
    def inventory_changed():
        hass.async_create_task(coordinator.async_request_refresh())
        async_dispatcher_send(hass, SIGNAL_INVENTORY)

    @callback
    def prune_devices():
        """Remove devices of equipment that was archived or deleted."""
        registry = dr.async_get(hass)
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            ids = {i[1] for i in device.identifiers if i[0] == DOMAIN}
            if ids and not ids & set(coordinator.data or {}):
                registry.async_remove_device(device.id)

    inventory.listeners = [inventory_changed]

    async def options_updated(hass, entry):
        """New diagnostic thresholds apply at once, without reloading the integration."""
        inventory.limits = resolve_limits(entry.options)
        inventory.options = dict(entry.options)
        coordinator.thresholds_changed()

    entry.async_on_unload(entry.add_update_listener(options_updated))
    entry.async_on_unload(coordinator.async_add_listener(prune_devices))
    prune_devices()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL,
        webcomponent_name="bms-equipment-builder-panel",
        sidebar_title="BMS Equipment Builder",
        sidebar_icon="mdi:factory",
        module_url=f"{STATIC_URL}/builder.js?v={VERSION}",
        require_admin=True,
    )
    # The drawing cards of generated dashboards; loaded by the frontend, no resource to add.
    frontend.add_extra_js_url(hass, CARDS_URL)
    data["cards"] = True
    data["active"] = True
    return True


async def async_unload_entry(hass, entry):
    data = hass.data.get(DOMAIN)
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if data:
        data["active"] = False
        data["inventory"].listeners = []
        if data.get("coordinator"):
            data["coordinator"].async_shutdown_tracking()
    ir.async_delete_issue(hass, DOMAIN, ISSUE_QUARANTINE)
    frontend.async_remove_panel(hass, PANEL, warn_if_unknown=False)
    if data and data.pop("cards", False):
        frontend.remove_extra_js_url(hass, CARDS_URL)
    return unloaded


def _inventory(hass):
    data = hass.data.get(DOMAIN)
    if data is None or not data.get("active"):
        raise ValueError("BMS Equipment Builder is not loaded")
    return data["inventory"]


def _reason(exc):
    """Short, human-readable cause for a quarantined inventory entry."""
    if isinstance(exc, KeyError):
        return f"Missing field: {exc.args[0] if exc.args else '?'}"
    if isinstance(exc, TypeError):
        return "Field has an invalid value type"
    return (str(exc) or type(exc).__name__)[:200]


def _user(connection):
    user = getattr(connection, "user", None)
    return (user.name or user.id) if user else "unknown"


def _live_context(hass, inventory, extra=None):
    """Sample the current state of each distinct binding, including unsaved draft points."""
    entities, shared = inventory.binding_index()
    if extra:
        entities = entities.union(
            eid for binding in extra["bindings"].values() if (eid := binding.get("entity_id"))
        )
    now = dt_util.utcnow()
    states = {}
    silence = _SourceSilence(hass, now)
    for entity in entities:
        state = hass.states.get(entity)
        if state is None:
            continue
        age = (now - _reported(state)).total_seconds()
        silent, scope = silence.of(entity, age)
        states[entity] = {
            "state": state.state,
            "unit": state.attributes.get("unit_of_measurement"),
            "age": age,
            "changed": (now - state.last_changed).total_seconds(),
            "silent": silent,
            "silent_scope": scope,
        }
    return {
        "entities": states.keys(),
        "states": states,
        "shared": shared,
        "limits": inventory.limits,
    }


def _reported(state):
    return getattr(state, "last_reported", None) or state.last_updated


class _SourceSilence:
    """How long the source behind an entity has been silent, for the stale check.

    Many integrations (ESPHome, MQTT, Zigbee, templates…) only send a value when it changes,
    so a steady reading is not a dead one. When the entity belongs to a device, the device is
    the heartbeat: the point is stale only when none of the device's entities has reported
    within the window. Without a device, a push integration gives no heartbeat to judge
    (its own 'unavailable' and the frozen-sensor rule cover failures), so it is never
    stale by age; polling or unknown sources keep the entity's own age.
    """

    PUSH = ("local_push", "cloud_push")

    def __init__(self, hass, now):
        self.hass, self.now = hass, now
        self.registry = er.async_get(hass)
        self.devices = {}
        self.push = {}

    def of(self, entity_id, age):
        entry = self.registry.async_get(entity_id)
        if entry is None:
            return age, "entity"
        if entry.device_id:
            return min(age, self._device(entry.device_id)), "device"
        if self._is_push(entry.platform):
            return None, "push"
        return age, "entity"

    def _device(self, device_id):
        if device_id not in self.devices:
            ages = [
                (self.now - _reported(st)).total_seconds()
                for ent in er.async_entries_for_device(self.registry, device_id)
                if (st := self.hass.states.get(ent.entity_id)) is not None
                and st.state not in ("unavailable", "unknown")
            ]
            self.devices[device_id] = min(ages, default=float("inf"))
        return self.devices[device_id]

    def _is_push(self, domain):
        if domain not in self.push:
            iot = None
            try:
                from homeassistant.loader import async_get_loaded_integration

                iot = async_get_loaded_integration(self.hass, domain).iot_class
            except Exception:  # noqa: BLE001 - unknown integration: treat as polling
                iot = None
            self.push[domain] = iot in self.PUSH
        return self.push[domain]


def _error(connection, message, exc):
    connection.send_error(message["id"], "invalid", str(exc))


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/catalog"})
@websocket_api.require_admin
@callback
def ws_catalog(hass, connection, msg):
    try:
        connection.send_result(msg["id"], _inventory(hass).catalog)
    except ValueError as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/list",
        vol.Optional("query"): vol.All(str, vol.Length(max=80)),
        vol.Optional("include_archived", default=True): bool,
    }
)
@websocket_api.require_admin
@callback
def ws_list(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        ctx = _live_context(hass, inventory)
        query = (msg.get("query") or "").casefold()
        items = sorted(
            (
                item
                for item in inventory.items.values()
                if (msg.get("include_archived", True) or not item["archived"])
                and (
                    not query
                    or any(
                        query in str(item.get(k, "")).casefold()
                        for k in ("id", "name", "location", "template_id")
                    )
                )
            ),
            key=lambda item: item["name"].casefold(),
        )
        connection.send_result(
            msg["id"],
            {
                "items": [inventory.summary(item, ctx) for item in items],
                "count": len(items),
                "quarantined": [
                    {
                        "id": key,
                        "revision": inventory.revision(raw),
                        "reason": inventory.quarantine_reasons.get(key, ""),
                    }
                    for key, raw in inventory.quarantine.items()
                ],
            },
        )
    except ValueError as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/save",
        vol.Required("equipment"): dict,
        vol.Required("expected_revision"): vol.All(int, vol.Range(min=0)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        previous = inventory.items.get(msg["equipment"].get("id"))
        record = await inventory.save(msg["equipment"], msg["expected_revision"])
        if previous is None:
            action = "created"
        elif record["archived"] != previous["archived"]:
            action = "archived" if record["archived"] else "restored"
        else:
            action = "updated"
        inventory.record_event(action, record["id"], _user(connection), record["revision"])
        inventory.remember(record, _user(connection))
        connection.send_result(msg["id"], inventory.summary(record, _live_context(hass, inventory)))
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/duplicate",
        vol.Required("equipment_id"): str,
        vol.Required("new_id"): str,
        vol.Required("name"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_duplicate(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        record = clone_record(
            inventory.get(msg["equipment_id"]), msg["new_id"], msg["name"], inventory.catalog
        )
        saved = await inventory.save(record, 0, duplicate=True)
        inventory.record_event(
            "duplicated from " + msg["equipment_id"], saved["id"], _user(connection), 1
        )
        inventory.remember(saved, _user(connection))
        connection.send_result(msg["id"], inventory.summary(saved, _live_context(hass, inventory)))
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/export", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_export(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        record = inventory.get(msg["equipment_id"])
        template = template_by_id(inventory.catalog, record["template_id"])
        result = await hass.async_add_executor_job(export_bundle, record, template)
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/validate", vol.Required("equipment"): dict}
)
@websocket_api.require_admin
@callback
def ws_validate(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        record = clean_record(msg["equipment"], inventory.catalog)
        template = template_by_id(inventory.catalog, record["template_id"])
        ctx = _live_context(hass, inventory, record)
        result = readiness(
            record,
            template,
            ctx["entities"],
            ctx["states"],
            ctx["shared"],
            ctx["limits"]["stale_s"],
        )
        result["insights"] = summarize(
            analyze(record, template, ctx["states"], ctx["limits"]),
            safety_coverage(record, template),
        )
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/simulation_sheet",
        vol.Required("block_type"): str,
        vol.Required("inputs"): dict,
        vol.Required("params"): dict,
        vol.Required("sheet_id"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_simulation_sheet(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        sheet = simulation_sheet(
            inventory.catalog, msg["block_type"], msg["inputs"], msg["params"], msg["sheet_id"]
        )
        connection.send_result(msg["id"], sheet)
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/import",
        vol.Required("content"): str,
        vol.Required("kind"): vol.In(["json", "zip"]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_import(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        record = await hass.async_add_executor_job(
            import_equipment, msg["content"], msg["kind"], inventory.catalog
        )
        connection.send_result(msg["id"], record)
    except (ValueError, TypeError, OSError) as exc:
        _error(connection, msg, exc)
    except Exception:
        connection.send_error(msg["id"], "invalid", "Invalid or unsupported engineering file")


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/import_many",
        vol.Required("records"): list,
        vol.Optional("dry_run", default=True): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_import_many(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        result = await inventory.import_many(msg["records"], msg["dry_run"])
        if result["saved"]:
            for equipment_id in result["ids"]:
                inventory.record_event("imported", equipment_id, _user(connection), 1)
                inventory.remember(inventory.items[equipment_id], _user(connection))
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/suggest", vol.Required("equipment"): dict}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_suggest(hass, connection, msg):
    try:
        inv = _inventory(hass)
        record = clean_record(msg["equipment"], inv.catalog)
        reserved = {
            eid
            for item in inv.items.values()
            if item["id"] != record["id"]
            for eid in (
                [b.get("entity_id") for b in item["bindings"].values()]
                + [e["entity_id"] for e in item.get("monitor_entities", [])]
            )
            if eid
        }
        entities = [
            {
                "entity_id": s.entity_id,
                "label": s.name,
                "unit": s.attributes.get("unit_of_measurement"),
            }
            for s in hass.states.async_all()
            if s.state not in ("unavailable", "unknown")
        ]
        result = await hass.async_add_executor_job(
            suggestions, record, inv.catalog, entities, reserved
        )
        connection.send_result(msg["id"], {"suggestions": result})
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


async def _lovelace_configs(hass):
    """Stored configs of existing dashboards, read only: {url_path: config}."""
    data = hass.data.get("lovelace")
    dashboards = getattr(data, "dashboards", None)
    if dashboards is None and isinstance(data, dict):
        dashboards = data.get("dashboards")
    out = {}
    for url_path, dashboard in (dashboards or {}).items():
        try:
            config = await dashboard.async_load(False)
        except Exception:  # YAML errors, empty dashboards, strategies: nothing to reuse
            continue
        if isinstance(config, dict):
            out[url_path or "lovelace"] = config
    return out


def _read_local(hass, url):
    """Text of a /local/ file inside this Home Assistant's www folder, or None."""
    rel = views._local_path(url)
    if rel is None:
        return None
    base = Path(hass.config.path("www")).resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        return None
    if path.stat().st_size > views.MAX_DRAWING_BYTES:
        return None
    return path.read_text(encoding="utf-8", errors="replace")


async def _drawing(hass, record, template, accepted=(), sources=None, generic=False):
    """(drawing, source) for one equipment: reused local drawing when verifiable, else generic."""
    if not generic:
        if sources is None:
            sources = views.view_sources(await _lovelace_configs(hass))
        source = views.match_source(sources, record, template)
        if source:
            svg = await hass.async_add_executor_job(_read_local, hass, source["image"])
            css = (
                await hass.async_add_executor_job(_read_local, hass, source["stylesheet"])
                if source.get("stylesheet")
                else None
            )
            drawing = await hass.async_add_executor_job(
                views.reuse_drawing, source, svg, css, record, template, accepted
            )
            if drawing:
                return drawing, drawing["source"]
    return views.generic_drawing(record, template), None


def _pid_summary(drawing, source, record, template):
    return {
        "source": source,
        "preview": views.preview_svg(drawing),
        "review": views.review(drawing, record, template),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/dashboard_preview",
        vol.Required("equipment_id"): str,
        vol.Optional("accepted", default=[]): [str],
        vol.Optional("generic", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_dashboard_preview(hass, connection, msg):
    """New monitoring dashboard for one saved equipment: P&ID view plus reference view."""
    try:
        result = await equipment_dashboard(
            hass, _inventory(hass), msg["equipment_id"], msg["accepted"], msg["generic"]
        )
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


def equipment_sections(hass, record, template):
    """Live info and dashboard sections of one equipment's curated monitor entities.

    The equipment's own buttons (for example an alarm reset) are added when their entity ID
    shares the prefix most of its entities share; nothing else is discovered. A button that
    belongs to another device is left out: two units of the same model share a prefix.
    """
    from . import extras, isometric

    bound = {b["entity_id"] for b in record.get("bindings", {}).values() if b.get("entity_id")}
    monitor = list(record.get("monitor_entities") or [])
    listed = {m.get("entity_id") for m in monitor}
    prefix = extras.entity_prefix(sorted(bound | {e for e in listed if e}))
    if prefix:
        registry = er.async_get(hass)

        def device(eid):
            entry = registry.async_get(eid)
            return entry.device_id if entry else None

        own = {device(e) for e in bound | listed if e} | {None}
        for state in hass.states.async_all(("button", "input_button")):
            if (
                state.object_id.startswith(prefix)
                and state.entity_id not in listed
                and device(state.entity_id) in own
            ):
                monitor.append(
                    {"entity_id": state.entity_id, "label": state.name, "category": "action"}
                )
    info = {}
    named = isometric.siblings(
        {t: b["entity_id"] for t, b in record.get("bindings", {}).items() if b.get("entity_id")}
    )
    drawn = {e for options in named.values() for e in options}
    for eid in bound | drawn | {m.get("entity_id") for m in monitor if m.get("entity_id")}:
        state = hass.states.get(eid)
        if state is not None:
            info[eid] = {
                "unit": state.attributes.get("unit_of_measurement"),
                "device_class": state.attributes.get("device_class"),
                "name": state.name,
            }
    sections = extras.classify({**record, "monitor_entities": monitor}, bound, info)
    return info, sections


async def dashboard_style(hass, options):
    """'native' or 'enhanced' for generated machine pages. 'auto' (the default) picks enhanced
    only when the custom:button-card and card-mod resources are registered in Lovelace."""
    choice = options.get("dashboard_style", "auto")
    if choice in ("native", "enhanced"):
        return choice
    data = hass.data.get("lovelace")
    resources = getattr(data, "resources", None)
    if resources is None and isinstance(data, dict):
        resources = data.get("resources")
    try:
        if not getattr(resources, "loaded", True):
            await resources.async_load()
        urls = " ".join(str(r.get("url", "")) for r in resources.async_items() or [])
    except Exception:  # no Lovelace resources (YAML errors, minimal setups): stay native
        return "native"
    return "enhanced" if "button-card" in urls and "card-mod" in urls else "native"


def locked_equipment(options):
    """Equipment IDs the options list as locked (comma, space or newline separated)."""
    return {x for x in re.split(r"[\s,;]+", str(options.get("locked_equipment") or "")) if x}


def machine_page(hass, inv, record, template, drawing, source, style, system=None):
    """The one-page view of a machine, with the integration's options applied."""
    info, sections = equipment_sections(hass, record, template)
    if not inv.options.get("original_view_link", True):
        # The generated page replaces the hand-made view: no button or link back to it.
        # The drawing reuse was already resolved from the real record by the caller.
        record = {**record, "dashboard_url": ""}
    return views.machine_view(
        record,
        template,
        drawing,
        source,
        overrides=overrides.mode_sensors(hass),
        sections=sections,
        info=info,
        operable=bool(inv.options.get("settings_views")),
        locked=record["id"] in locked_equipment(inv.options),
        grafana_panel=inv.options.get("grafana_panel") or None,
        style=style,
        system=system,
        pid_views=inv.options.get("pid_views", "both"),
    )


async def equipment_dashboard(hass, inv, equipment_id, accepted=(), generic=False):
    """url_path, title, config and P&ID review of one equipment's monitoring dashboard."""
    record = inv.get(equipment_id)
    if record["archived"]:
        raise ValueError("Archived equipment")
    template = template_by_id(inv.catalog, record["template_id"])
    drawing, source = await _drawing(hass, record, template, set(accepted), generic=generic)
    style = await dashboard_style(hass, inv.options)
    writable = bool(inv.options.get("settings_views")) and record["id"] not in locked_equipment(
        inv.options
    )
    unit, ups_page = await ups.dashboard_view(hass, record, writable)
    view = unit or machine_page(hass, inv, record, template, drawing, source, style)
    config = {"views": [view]}  # one page per machine
    return {
        "url_path": "bms-eq-" + record["id"].replace("_", "-"),
        "title": record["name"],
        "config": config,
        "pid": _pid_summary(drawing, source, record, template),
        "overrides": override_summary(hass, inv, record, drawing),
        "isometric": views.isometric_of(view),
        "ups_page": ups_page,
    }


def override_summary(hass, inv, record, drawing):
    """Which output symbols the page makes holdable for Auto/Manual, and the controller's
    outputs still waiting for a confirmed link (shown in the preview for review)."""
    sensors = overrides.mode_sensors(hass)
    writable = bool(inv.options.get("settings_views")) and record["id"] not in locked_equipment(
        inv.options
    )
    placed = []
    card = drawing.get("floorplan_card")
    if writable and isinstance(card, dict):
        _card, placed = overrides.apply(
            card, overrides.links(record, sensors, overrides.referenced(card))
        )
    return {
        "enabled": writable,
        "placed": placed,
        "candidates": overrides.candidates(hass, record, sensors),
    }


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/systems"})
@websocket_api.require_admin
@callback
def ws_systems(hass, connection, msg):
    inv = _inventory(hass)
    connection.send_result(
        msg["id"], {"systems": sorted(inv.systems.values(), key=lambda s: s["id"])}
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/system_save",
        vol.Required("system"): dict,
        vol.Required("expected_revision"): int,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_system_save(hass, connection, msg):
    try:
        inv = _inventory(hass)
        saved = await inv.save_system(msg["system"], msg["expected_revision"])
        inv.record_event(
            f"system {saved['id']} saved", saved["id"], _user(connection), saved["revision"]
        )
        connection.send_result(msg["id"], saved)
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/system_delete",
        vol.Required("system_id"): str,
        vol.Required("expected_revision"): int,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_system_delete(hass, connection, msg):
    try:
        inv = _inventory(hass)
        await inv.delete_system(msg["system_id"], msg["expected_revision"])
        connection.send_result(msg["id"], {"deleted": True})
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/system_preview",
        vol.Required("system"): dict,
        vol.Optional("accepted", default={}): {str: [str]},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_system_preview(hass, connection, msg):
    """Composition, overview and dashboard config of a system (saved or not); nothing is written."""
    try:
        result = await system_dashboard(hass, _inventory(hass), msg["system"], msg["accepted"])
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


async def system_dashboard(hass, inv, raw_system, accepted=None):
    """Validated system, composition, overview and dashboard config; nothing is written."""
    accepted = accepted or {}
    system = clean_system(
        {k: v for k, v in raw_system.items() if k not in ("revision", "updated")},
        inv.items,
        inv.catalog,
    )
    sources = views.view_sources(await _lovelace_configs(hass))
    registry = er.async_get(hass)
    members, drawings, health, pids, problems, pages = [], {}, {}, {}, {}, {}
    url_path = "bms-sys-" + system["id"].replace("_", "-")
    style = await dashboard_style(hass, inv.options)
    operable = False
    for eid in system["members"]:
        record = inv.items[eid]
        template = template_by_id(inv.catalog, record["template_id"])
        members.append((record, template))
        drawing, source = await _drawing(
            hass, record, template, set(accepted.get(eid, [])), sources
        )
        drawings[eid] = (drawing, source)
        pids[eid] = _pid_summary(drawing, source, record, template)
        entity = registry.async_get_entity_id("sensor", DOMAIN, f"{eid}_health")
        if entity:
            health[eid] = entity
        problem = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{eid}_problem")
        if problem:
            problems[eid] = problem
        # Match the options applied when each page is built, even if they changed
        # while the drawing was being processed in the executor.
        operable |= bool(inv.options.get("settings_views")) and eid not in locked_equipment(
            inv.options
        )
        pages[eid] = machine_page(
            hass,
            inv,
            record,
            template,
            drawing,
            source,
            style,
            (system["name"], f"/{url_path}/system"),
        )
    overview = views.system_overview(system, members)
    return {
        "system": system,
        "url_path": url_path,
        "title": system["name"],
        "composition": composition(system, inv.items, inv.catalog),
        "overview": views.data_uri(overview["svg"]),
        "operable": operable,
        "pid": pids,
        "config": views.system_config(
            system, members, drawings, health, url_path, pages, style, problems
        ),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/template_sheet",
        vol.Required("equipment"): dict,
        vol.Required("inputs"): dict,
        vol.Required("sheet_id"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_template_sheet(hass, connection, msg):
    try:
        inv = _inventory(hass)
        connection.send_result(
            msg["id"], template_sheet(inv.catalog, msg["equipment"], msg["inputs"], msg["sheet_id"])
        )
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/delete",
        vol.Required("equipment_id"): str,
        vol.Required("expected_revision"): vol.Any(None, vol.All(int, vol.Range(min=1))),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        await inventory.delete(msg["equipment_id"], msg["expected_revision"])
        inventory.record_event(
            "deleted", msg["equipment_id"], _user(connection), msg["expected_revision"]
        )
        inventory.sync_repair()
        connection.send_result(msg["id"], {"deleted": True})
    except ValueError as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/backup"})
@websocket_api.require_admin
@callback
def ws_backup(hass, connection, msg):
    """Full inventory snapshot for download; items re-import with import_many."""
    try:
        connection.send_result(msg["id"], _inventory(hass).backup())
    except ValueError as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/activity",
        vol.Optional("limit", default=50): vol.All(int, vol.Range(min=1, max=AUDIT_MAX)),
    }
)
@websocket_api.require_admin
@callback
def ws_activity(hass, connection, msg):
    """Most recent inventory changes, newest first."""
    try:
        events = _inventory(hass).audit[-msg["limit"] :]
        connection.send_result(msg["id"], {"events": list(reversed(events))})
    except ValueError as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/history", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@callback
def ws_history(hass, connection, msg):
    """Saved revisions of one equipment record, newest first (no record bodies)."""
    try:
        inventory = _inventory(hass)
        current = inventory.items.get(msg["equipment_id"])
        entries = inventory.history.get(msg["equipment_id"], [])
        connection.send_result(
            msg["id"],
            {
                "equipment_id": msg["equipment_id"],
                "current_revision": current["revision"] if current else None,
                "revisions": [
                    {
                        "revision": e["revision"],
                        "saved": e["saved"],
                        "user": e["user"],
                        "name": e["record"].get("name", ""),
                        "archived": e["record"].get("archived", False),
                        "mapped": sum(
                            1
                            for b in e["record"].get("bindings", {}).values()
                            if b.get("entity_id")
                        ),
                    }
                    for e in reversed(entries)
                ],
            },
        )
    except ValueError as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/restore_revision",
        vol.Required("equipment_id"): str,
        vol.Required("revision"): vol.All(int, vol.Range(min=1)),
        vol.Required("expected_revision"): vol.All(int, vol.Range(min=0)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_restore_revision(hass, connection, msg):
    """Save an earlier revision as a new revision; a deleted record is re-created."""
    try:
        inventory = _inventory(hass)
        content = inventory.snapshot(msg["equipment_id"], msg["revision"])
        record = await inventory.save(content, msg["expected_revision"])
        user = _user(connection)
        inventory.record_event(
            f"reverted to rev {msg['revision']}", record["id"], user, record["revision"]
        )
        inventory.remember(record, user)
        connection.send_result(msg["id"], inventory.summary(record, _live_context(hass, inventory)))
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/points_schedule"})
@websocket_api.require_admin
@callback
def ws_points_schedule(hass, connection, msg):
    """Points schedule of every active record as CSV text, with live values."""
    try:
        inventory = _inventory(hass)
        ctx = _live_context(hass, inventory)
        content = points_schedule(
            inventory.items.values(),
            inventory.catalog,
            ctx["states"],
            ctx["shared"],
            ctx["limits"]["stale_s"],
        )
        stamp = dt_util.now().strftime("%Y-%m-%d")
        connection.send_result(
            msg["id"], {"filename": f"bms-points-schedule-{stamp}.csv", "content": content}
        )
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


def _suggest_all(inventory, entities):
    """Suggestions for every active equipment, each excluding entities bound elsewhere."""
    bound = {}
    for item in inventory.items.values():
        for binding in item["bindings"].values():
            if binding.get("entity_id"):
                bound.setdefault(binding["entity_id"], set()).add(item["id"])
    report, totals = [], {"equipment": 0, "points": 0, "confident": 0}
    for item in sorted(inventory.items.values(), key=lambda r: r["id"]):
        if item["archived"]:
            continue
        reserved = {eid for eid, owners in bound.items() if owners - {item["id"]}}
        rows = suggestions(item, inventory.catalog, entities, reserved)
        if not rows:
            continue
        confident = sum(1 for r in rows if r["unique"])
        report.append(
            {"id": item["id"], "name": item["name"], "rows": rows, "confident": confident}
        )
        totals["equipment"] += 1
        totals["points"] += len(rows)
        totals["confident"] += confident
    return {"equipment": report, "totals": totals}


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/suggest_all"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_suggest_all(hass, connection, msg):
    """Mapping opportunities across the whole inventory. Read-only; nothing is applied."""
    try:
        inventory = _inventory(hass)
        entities = [
            {
                "entity_id": s.entity_id,
                "label": s.name,
                "unit": s.attributes.get("unit_of_measurement"),
            }
            for s in hass.states.async_all()
            if s.state not in ("unavailable", "unknown")
        ]
        result = await hass.async_add_executor_job(_suggest_all, inventory, entities)
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


PATCH_FIELDS = (
    "bindings",
    "controller",
    "location",
    "notes",
    "lifecycle",
    "archived",
    "checks",
    "not_applicable",
    "output_overrides",
)
PATCH_CHECK_FIELDS = ("result", "evidence")
PATCH_BINDING_FIELDS = ("protocol", "entity_id", "settings", "unit_verified", "notes")


def apply_patch(record, changes):
    """Merge a partial change into a saved record; validation happens on save."""
    if not isinstance(changes, dict) or not changes or set(changes) - set(PATCH_FIELDS):
        raise ValueError("Patch may only change: " + ", ".join(PATCH_FIELDS))
    merged = {
        k: copy.deepcopy(v)
        for k, v in record.items()
        if k not in ("revision", "created", "updated")
    }
    for tag, change in (changes.get("bindings") or {}).items():
        if change is None:
            merged["bindings"].pop(tag, None)
            continue
        if not isinstance(change, dict) or set(change) - set(PATCH_BINDING_FIELDS):
            raise ValueError(f"Invalid binding patch for {tag}")
        merged["bindings"][tag] = {**merged["bindings"].get(tag, {}), **change}
    if "controller" in changes:
        if not isinstance(changes["controller"], dict):
            raise ValueError("Invalid controller patch")
        merged["controller"] = {**merged.get("controller", {}), **changes["controller"]}
    for key in ("location", "notes", "lifecycle"):
        if key in changes:
            merged[key] = changes[key]
    if "archived" in changes:
        if not isinstance(changes["archived"], bool):
            raise ValueError("archived must be true or false")
        merged["archived"] = changes["archived"]
    if "not_applicable" in changes:
        if not isinstance(changes["not_applicable"], dict):
            raise ValueError("not_applicable must be an object of point: reason")
        na = dict(merged.get("not_applicable") or {})
        for tag, reason in changes["not_applicable"].items():
            if reason is None:
                na.pop(tag, None)
            else:
                na[tag] = reason
        merged["not_applicable"] = na
    if "output_overrides" in changes:
        # the whole list: links are reviewed together
        merged["output_overrides"] = changes["output_overrides"]
    for test, change in (changes.get("checks") or {}).items():
        if not isinstance(change, dict) or set(change) - set(PATCH_CHECK_FIELDS):
            raise ValueError(f"Invalid checklist patch for {test}")
        merged.setdefault("checks", {})
        merged["checks"][test] = {
            **{"result": "pending", "evidence": ""},
            **merged["checks"].get(test, {}),
            **change,
        }
    return merged


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/patch",
        vol.Required("equipment_id"): str,
        vol.Required("expected_revision"): vol.All(int, vol.Range(min=1)),
        vol.Required("changes"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_patch(hass, connection, msg):
    """Partial update of one equipment (bindings, controller, location, notes, lifecycle)."""
    try:
        inventory = _inventory(hass)
        current = inventory.get(msg["equipment_id"])
        merged = apply_patch(current, msg["changes"])
        record = await inventory.save(merged, msg["expected_revision"])
        user = _user(connection)
        changes = msg["changes"]
        if set(changes) == {"archived"}:
            action = "archived" if changes["archived"] else "restored"
        else:
            detail = ", ".join(
                [f"binding {t}" for t in (changes.get("bindings") or {})]
                + [f"check {t}" for t in (changes.get("checks") or {})]
                + [k for k in changes if k not in ("bindings", "checks")]
            )
            action = f"updated ({detail})"
        inventory.record_event(action, record["id"], user, record["revision"])
        inventory.remember(record, user)
        connection.send_result(msg["id"], inventory.summary(record, _live_context(hass, inventory)))
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/verify_units",
        vol.Required("equipment_id"): str,
        vol.Required("expected_revision"): vol.All(int, vol.Range(min=1)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_verify_units(hass, connection, msg):
    """Mark units verified only where the live entity unit equals the template unit."""
    try:
        inventory = _inventory(hass)
        current = inventory.get(msg["equipment_id"])
        ctx = _live_context(hass, inventory)
        template = template_by_id(inventory.catalog, current["template_id"])
        result = readiness(
            current,
            template,
            ctx["entities"],
            ctx["states"],
            ctx["shared"],
            ctx["limits"]["stale_s"],
        )
        tags = [t for t in result["unit_matches"] if not current["bindings"][t]["unit_verified"]]
        if not tags:
            if current["revision"] != msg["expected_revision"]:
                raise ValueError("Revision conflict. Reload the equipment and try again.")
            connection.send_result(
                msg["id"], {"verified": [], "record": inventory.summary(current, ctx)}
            )
            return
        merged = apply_patch(current, {"bindings": {t: {"unit_verified": True} for t in tags}})
        record = await inventory.save(merged, msg["expected_revision"])
        user = _user(connection)
        inventory.record_event(
            f"units verified against live entities ({len(tags)})",
            record["id"],
            user,
            record["revision"],
        )
        inventory.remember(record, user)
        connection.send_result(
            msg["id"],
            {"verified": tags, "record": inventory.summary(record, _live_context(hass, inventory))},
        )
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/monitoring_sheet", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@callback
def ws_monitoring_sheet(hass, connection, msg):
    """BAS Wire Sheet monitoring draft for one saved equipment (read, check and display only)."""
    try:
        inventory = _inventory(hass)
        record = inventory.get(msg["equipment_id"])
        connection.send_result(
            msg["id"], monitoring_sheet(inventory.catalog, record, inventory.limits)
        )
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/report", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@callback
def ws_report(hass, connection, msg):
    """Standalone HTML engineering report for one equipment."""
    from .report import equipment_report

    try:
        inventory = _inventory(hass)
        record = inventory.get(msg["equipment_id"])
        template = template_by_id(inventory.catalog, record["template_id"])
        ctx = _live_context(hass, inventory)
        coordinator = (hass.data.get(DOMAIN) or {}).get("coordinator")
        status = (coordinator.data or {}).get(record["id"]) if coordinator else None
        if status is None:
            status = equipment_status(record, template, ctx)
        activity = [e for e in inventory.audit if e.get("equipment_id") == record["id"]][-20:]
        generated = dt_util.now().strftime("%Y-%m-%d %H:%M %Z")
        html = equipment_report(
            record, template, status, ctx["states"], list(reversed(activity)), generated
        )
        stamp = dt_util.now().strftime("%Y-%m-%d")
        connection.send_result(
            msg["id"], {"filename": f"{record['id']}-report-{stamp}.html", "content": html}
        )
    except (ValueError, TypeError) as exc:
        _error(connection, msg, exc)
