"""Admin-only equipment engineering panel for HA-BMS."""

from __future__ import annotations

import asyncio
import copy
import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .catalog import VERSION, load_catalog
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
from . import control, rename, views
from .systems import clean_system, composition
from .wizard import dashboard_config, monitoring_sheet, suggestions, template_sheet

DOMAIN = "bms_equipment_builder"
PANEL = "bms-equipment-builder"
STATIC_URL = "/bms_equipment_builder_static"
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
        self.quarantine = {}
        self.quarantine_reasons = {}
        self.audit = []
        self.history = {}
        self.listeners = []
        self.limits = resolve_limits()
        self.locked = frozenset()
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
            ws_operate_points,
            ws_write,
            ws_entity_preview,
            ws_entity_apply,
        ):
            websocket_api.async_register_command(hass, command)
        _register_write_service(hass)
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
    inventory.locked = locked_from(entry.options)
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
        inventory.locked = locked_from(entry.options)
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


def _entity_ids(hass):
    return set(hass.states.async_entity_ids())


def _live_context(hass, inventory, extra=None):
    """Entity ids, live state of bound entities and bindings shared across equipment."""
    shared = {}
    for item in inventory.items.values():
        if item["archived"]:
            continue
        for tag, binding in item["bindings"].items():
            if binding.get("entity_id"):
                shared.setdefault(binding["entity_id"], []).append((item["id"], tag))
    now = dt_util.utcnow()
    states = {}
    for record in [*inventory.items.values(), *([extra] if extra else [])]:
        for binding in record["bindings"].values():
            entity = binding.get("entity_id")
            if not entity or entity in states:
                continue
            state = hass.states.get(entity)
            if state is None:
                continue
            reported = getattr(state, "last_reported", None) or state.last_updated
            states[entity] = {
                "state": state.state,
                "unit": state.attributes.get("unit_of_measurement"),
                "age": (now - reported).total_seconds(),
                "changed": (now - state.last_changed).total_seconds(),
            }
    return {
        "entities": _entity_ids(hass),
        "states": states,
        "shared": shared,
        "limits": inventory.limits,
    }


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


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/list"})
@websocket_api.require_admin
@callback
def ws_list(hass, connection, msg):
    try:
        inventory = _inventory(hass)
        ctx = _live_context(hass, inventory)
        items = sorted(inventory.items.values(), key=lambda item: item["name"].casefold())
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
            drawing = views.reuse_drawing(source, svg, css, record, template, accepted)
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
        inv = _inventory(hass)
        record = inv.get(msg["equipment_id"])
        if record["archived"]:
            raise ValueError("Archived equipment")
        template = template_by_id(inv.catalog, record["template_id"])
        drawing, source = await _drawing(
            hass, record, template, set(msg["accepted"]), generic=msg["generic"]
        )
        reference = dashboard_config(record, template)["views"][0]
        operate = _operate_map(hass, inv, record, template)
        config = {
            "views": [
                views.equipment_view(record, template, drawing, source, operate=operate),
                {**reference, "title": "Reference", "path": "reference", "icon": "mdi:book"},
            ]
        }
        connection.send_result(
            msg["id"],
            {
                "url_path": "bms-eq-" + record["id"].replace("_", "-"),
                "title": record["name"],
                "config": config,
                "pid": _pid_summary(drawing, source, record, template),
            },
        )
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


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
        inv = _inventory(hass)
        system = clean_system(
            {k: v for k, v in msg["system"].items() if k not in ("revision", "updated")},
            inv.items,
            inv.catalog,
        )
        sources = views.view_sources(await _lovelace_configs(hass))
        registry = er.async_get(hass)
        members, drawings, health, pids = [], {}, {}, {}
        for eid in system["members"]:
            record = inv.items[eid]
            template = template_by_id(inv.catalog, record["template_id"])
            members.append((record, template))
            drawing, source = await _drawing(
                hass, record, template, set(msg["accepted"].get(eid, [])), sources
            )
            drawings[eid] = (drawing, source)
            pids[eid] = _pid_summary(drawing, source, record, template)
            entity = registry.async_get_entity_id("sensor", DOMAIN, f"{eid}_health")
            if entity:
                health[eid] = entity
        url_path = "bms-sys-" + system["id"].replace("_", "-")
        overview = views.system_overview(system, members)
        connection.send_result(
            msg["id"],
            {
                "system": system,
                "url_path": url_path,
                "title": system["name"],
                "composition": composition(system, inv.items, inv.catalog),
                "overview": views.data_uri(overview["svg"]),
                "pid": pids,
                "config": views.system_config(
                    system,
                    members,
                    drawings,
                    health,
                    url_path,
                    {r["id"]: _operate_map(hass, inv, r, t) for r, t in members},
                ),
            },
        )
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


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


PATCH_FIELDS = ("bindings", "controller", "location", "notes", "lifecycle")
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
        detail = ", ".join(
            [f"binding {t}" for t in (msg["changes"].get("bindings") or {})]
            + [k for k in msg["changes"] if k != "bindings"]
        )
        inventory.record_event(f"updated ({detail})", record["id"], user, record["revision"])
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


def _operate_map(hass, inv, record, template):
    points = control.writable_points(record, template, _states_of(hass, record), inv.locked)
    return {p["entity_id"]: p for p in points}


def locked_from(options):
    """Equipment IDs the administrator locked against writes (options, comma separated)."""
    raw = (options or {}).get("locked_equipment", "")
    return frozenset(x.strip() for x in str(raw).split(",") if x.strip())


def _states_of(hass, record):
    return {e: hass.states.get(e) for e in control._entities(record)}


def _user_info(connection_or_user):
    user = getattr(connection_or_user, "user", connection_or_user)
    return {"id": getattr(user, "id", None), "name": getattr(user, "name", None) or "unknown"}


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/operate_points", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@callback
def ws_operate_points(hass, connection, msg):
    """Writable entities of one equipment with their state and limits."""
    try:
        inv = _inventory(hass)
        record = inv.get(msg["equipment_id"])
        template = template_by_id(inv.catalog, record["template_id"])
        connection.send_result(
            msg["id"],
            {
                "equipment_id": record["id"],
                "locked": record["id"] in inv.locked,
                "points": control.writable_points(
                    record, template, _states_of(hass, record), inv.locked
                ),
            },
        )
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/write",
        vol.Required("equipment_id"): str,
        vol.Required("entity_id"): str,
        vol.Required("command"): vol.In(["on", "off", "toggle", "set", "press"]),
        vol.Optional("value"): vol.Any(str, int, float, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_write(hass, connection, msg):
    """One guarded write, confirmed by the operator in the panel."""
    try:
        result = await control.write(
            hass,
            _inventory(hass),
            msg["equipment_id"],
            msg["entity_id"],
            msg["command"],
            msg.get("value"),
            _user_info(connection),
        )
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError, KeyError, HomeAssistantError) as exc:
        _error(connection, msg, exc)


def _register_write_service(hass):
    """bms_equipment_builder.write for dashboard taps: same guardrails, administrators only."""
    if hass.services.has_service(DOMAIN, "write"):
        return

    async def handle(call):
        user = (
            await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        )
        if user is None or not user.is_admin:
            raise Unauthorized()
        await control.write(
            hass,
            _inventory(hass),
            call.data["equipment_id"],
            call.data["entity_id"],
            call.data["command"],
            call.data.get("value"),
            _user_info(user),
        )

    hass.services.async_register(
        DOMAIN,
        "write",
        handle,
        schema=vol.Schema(
            {
                vol.Required("equipment_id"): str,
                vol.Required("entity_id"): str,
                vol.Required("command"): vol.In(["on", "off", "toggle", "set", "press"]),
                vol.Optional("value"): vol.Any(str, int, float, None),
            }
        ),
    )


async def _dashboard_stores(hass):
    """Storage-mode dashboards that can be saved: {url_path: (store, config)}."""
    data = hass.data.get("lovelace")
    dashboards = getattr(data, "dashboards", None)
    if dashboards is None and isinstance(data, dict):
        dashboards = data.get("dashboards")
    out = {}
    for url_path, dashboard in (dashboards or {}).items():
        if getattr(dashboard, "mode", None) != "storage" or not hasattr(dashboard, "async_save"):
            continue
        try:
            config = await dashboard.async_load(False)
        except Exception:
            continue
        if isinstance(config, dict):
            out[url_path or "lovelace"] = (dashboard, config)
    return out


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/entity_preview",
        vol.Required("entity_id"): str,
        vol.Optional("new_entity_id"): vol.Any(str, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_entity_preview(hass, connection, msg):
    """Every place that mentions an entity ID, before renaming it. Nothing is written."""
    try:
        result = await rename.preview(
            hass,
            _inventory(hass),
            await _dashboard_stores(hass),
            msg["entity_id"],
            msg.get("new_entity_id"),
        )
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError, KeyError) as exc:
        _error(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/entity_apply",
        vol.Required("entity_id"): str,
        vol.Optional("new_entity_id"): vol.Any(str, None),
        vol.Optional("name"): vol.Any(str, None),
        vol.Optional("icon"): vol.Any(str, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_entity_apply(hass, connection, msg):
    """Edit the entity and carry a new entity ID into records, dashboards and YAML."""
    try:
        result = await rename.apply(
            hass,
            _inventory(hass),
            await _dashboard_stores(hass),
            msg["entity_id"],
            msg.get("new_entity_id"),
            msg.get("name"),
            msg.get("icon"),
            _user_info(connection)["name"],
        )
        connection.send_result(msg["id"], result)
    except (ValueError, TypeError, KeyError, HomeAssistantError) as exc:
        _error(connection, msg, exc)
