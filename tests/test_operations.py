"""Repairs warning, activity trail, inventory backup and diagnostics."""

import pytest
from aiohttp.resolver import ThreadedResolver
from homeassistant.helpers import issue_registry as ir

from custom_components.bms_equipment_builder import (
    BACKUP_SCHEMA,
    DOMAIN,
    ISSUE_QUARANTINE,
    Inventory,
    ws_activity,
    ws_backup,
    ws_delete,
    ws_save,
)
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.diagnostics import (
    async_get_config_entry_diagnostics,
)

DRAFT = {
    "id": "ops_unit",
    "name": "Private Name",
    "template_id": "ahu_heat",
    "location": "Private Room",
    "notes": "private note",
}


@pytest.fixture
async def setup(hass, hass_ws_client, monkeypatch):
    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    inv = Inventory(hass, load_catalog())
    hass.data[DOMAIN] = {"inventory": inv, "active": True}
    from homeassistant.components import websocket_api

    for command in (ws_activity, ws_backup, ws_delete, ws_save):
        websocket_api.async_register_command(hass, command)
    return inv, await hass_ws_client(hass)


async def request(client, op, **payload):
    await client.send_json_auto_id({"type": DOMAIN + "/" + op, **payload})
    response = await client.receive_json()
    assert response["success"], response
    return response["result"]


async def test_repair_issue_follows_quarantine(hass, setup):
    inv, client = setup
    issues = ir.async_get(hass)
    inv.sync_repair()
    assert issues.async_get_issue(DOMAIN, ISSUE_QUARANTINE) is None

    await inv.store.async_save({"items": {"bad_one": None}})
    await inv.load()
    inv.sync_repair()
    issue = issues.async_get_issue(DOMAIN, ISSUE_QUARANTINE)
    assert issue.severity == ir.IssueSeverity.WARNING
    assert issue.translation_placeholders == {"count": "1", "ids": "bad_one"}

    await request(client, "delete", equipment_id="bad_one", expected_revision=None)
    assert issues.async_get_issue(DOMAIN, ISSUE_QUARANTINE) is None


async def test_activity_and_backup(hass, setup):
    inv, client = setup
    saved = await request(client, "save", equipment=DRAFT, expected_revision=0)
    archived = await request(
        client, "save", equipment=dict(DRAFT, archived=True), expected_revision=saved["revision"]
    )
    backup = await request(client, "backup")
    assert backup["schema"] == BACKUP_SCHEMA
    assert [item["id"] for item in backup["items"]] == ["ops_unit"]
    await request(client, "delete", equipment_id="ops_unit", expected_revision=archived["revision"])

    events = (await request(client, "activity", limit=10))["events"]
    assert [e["action"] for e in events] == ["deleted", "archived", "created"]
    assert all(e["equipment_id"] == "ops_unit" and e["user"] for e in events)
    assert inv.audit_store.key == f"{DOMAIN}.audit"


async def test_diagnostics_hold_no_site_details(hass, setup):
    inv, _ = setup
    await inv.save(DRAFT, 0)
    await inv.store.async_save({"items": {**inv.items, "bad_one": None}})
    await inv.load()
    inv.record_event("created", "ops_unit", "Private User", 1)

    diag = await async_get_config_entry_diagnostics(hass, None)
    assert diag["inventory"]["count"] == 1
    assert diag["inventory"]["by_template"] == {"ahu_heat": 1}
    assert diag["quarantine"] == [{"id": "bad_one", "reason": "Equipment record must be an object"}]
    text = repr(diag)
    for private in ("Private Name", "Private Room", "private note", "Private User"):
        assert private not in text
