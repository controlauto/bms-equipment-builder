"""Admin-only equipment engineering panel for HA-BMS."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .catalog import VERSION, load_catalog
from .model import (
    clean_record,
    clone_record,
    export_bundle,
    import_equipment,
    readiness,
    simulation_sheet,
    template_by_id,
    utc_now,
)
from .wizard import dashboard_config, suggestions, template_sheet

DOMAIN = "bms_equipment_builder"
PANEL = "bms-equipment-builder"
STATIC_URL = "/bms_equipment_builder_static"
_LOGGER = logging.getLogger(__name__)
MAX_EQUIPMENT = 500
AUDIT_MAX = 200
ISSUE_QUARANTINE = "quarantined_equipment"
BACKUP_SCHEMA = "bms-equipment-inventory/1"


class Inventory:
    def __init__(self, hass, catalog):
        self.hass = hass
        self.store = Store(hass, 1, f"{DOMAIN}.inventory")
        # Separate store: inventory records keep their 1.2.0 shape, so a rollback still loads.
        self.audit_store = Store(hass, 1, f"{DOMAIN}.audit")
        self.catalog = catalog
        self.items = {}
        self.quarantine = {}
        self.quarantine_reasons = {}
        self.audit = []
        self.lock = asyncio.Lock()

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
            return {"count": len(ids), "ids": ids, "saved": True}

    def get(self, equipment_id):
        record = self.items.get(equipment_id)
        if record is None:
            raise ValueError("Equipment not found")
        return record

    def summary(self, record, entity_ids):
        template = template_by_id(self.catalog, record["template_id"])
        return {
            **record,
            "template_name": template["name"],
            "readiness": readiness(record, template, entity_ids),
        }


async def async_setup_entry(hass, entry):
    data = hass.data.get(DOMAIN)
    catalog = await hass.async_add_executor_job(load_catalog)
    if data is None:
        inventory = Inventory(hass, catalog)
        await inventory.load()
        await inventory.load_audit()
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
    if data:
        data["active"] = False
    ir.async_delete_issue(hass, DOMAIN, ISSUE_QUARANTINE)
    frontend.async_remove_panel(hass, PANEL, warn_if_unknown=False)
    return True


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
        ids = _entity_ids(hass)
        items = sorted(inventory.items.values(), key=lambda item: item["name"].casefold())
        connection.send_result(
            msg["id"],
            {
                "items": [inventory.summary(item, ids) for item in items],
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
        connection.send_result(msg["id"], inventory.summary(record, _entity_ids(hass)))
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
        connection.send_result(msg["id"], inventory.summary(saved, _entity_ids(hass)))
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
        connection.send_result(msg["id"], readiness(record, template, _entity_ids(hass)))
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


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/dashboard_preview", vol.Required("equipment_id"): str}
)
@websocket_api.require_admin
@callback
def ws_dashboard_preview(hass, connection, msg):
    try:
        inv = _inventory(hass)
        record = inv.get(msg["equipment_id"])
        if record["archived"]:
            raise ValueError("Archived equipment")
        template = template_by_id(inv.catalog, record["template_id"])
        connection.send_result(
            msg["id"],
            {
                "url_path": "bms-eq-" + record["id"].replace("_", "-"),
                "title": record["name"],
                "config": dashboard_config(record, template),
            },
        )
    except (ValueError, TypeError) as exc:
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
