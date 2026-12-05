import pytest
from aiohttp.resolver import ThreadedResolver

from custom_components.bms_equipment_builder import (
    DOMAIN,
    Inventory,
    ws_delete,
    ws_duplicate,
    ws_list,
)
from custom_components.bms_equipment_builder.catalog import load_catalog
from custom_components.bms_equipment_builder.model import simulation_sheet
from custom_components.bms_equipment_builder.wizard import template_sheet

DRAFT = {"id": "test_unit", "name": "Test unit", "template_id": "ahu_heat"}


@pytest.fixture
async def inventory(hass, hass_storage, hass_ws_client, monkeypatch):
    # The loopback client needs no c-ares process-wide DNS cleanup thread.
    monkeypatch.setattr("aiohttp.connector.DefaultResolver", ThreadedResolver)
    inv = Inventory(hass, load_catalog())
    hass.data[DOMAIN] = {"inventory": inv, "active": True}
    from homeassistant.components import websocket_api

    for command in (ws_delete, ws_duplicate, ws_list):
        websocket_api.async_register_command(hass, command)
    client = await hass_ws_client(hass)
    return inv, client


async def request(client, op, **payload):
    await client.send_json_auto_id({"type": DOMAIN + "/" + op, **payload})
    return await client.receive_json()


async def test_quarantine(inventory, caplog):
    inv, client = inventory
    valid = await inv.save(DRAFT, 0)
    invalid = {
        "missing_template": dict(valid, id="missing_template", template_id="missing"),
        "missing_date": {k: v for k, v in dict(valid, id="missing_date").items() if k != "updated"},
        "invalid_protocol": dict(valid, id="invalid_protocol", protocol=[]),
        "broken": None,
    }
    await inv.store.async_save({"items": {valid["id"]: valid, **invalid}})
    await inv.load()
    assert inv.quarantine == invalid
    assert all(key in caplog.text for key in invalid)
    response = await request(client, "list")
    quarantined = {r["id"]: r["reason"] for r in response["result"]["quarantined"]}
    assert set(quarantined) == set(invalid)
    assert quarantined["missing_template"] == "Unknown equipment template"
    assert quarantined["missing_date"] == "Missing field: updated"
    assert quarantined["invalid_protocol"] == "Field has an invalid value type"
    assert quarantined["broken"] == "Equipment record must be an object"
    assert "Quarantined equipment 'missing_date': Missing field: updated" in caplog.text
    for key in ("test_unit", "missing_date"):
        response = await request(
            client, "duplicate", equipment_id="test_unit", new_id=key, name="Copy"
        )
        assert response["error"]["message"] == "Equipment ID already exists"
    await inv.import_many([dict(DRAFT, id="new_id")])
    await inv.save(dict(valid, name="Updated"), 1)
    persisted = (await inv.store.async_load())["items"]
    assert {key: persisted[key] for key in invalid} == invalid
    response = await request(client, "delete", equipment_id="broken", expected_revision=None)
    assert response["success"]
    assert "broken" not in (await inv.store.async_load())["items"]


async def test_delete(inventory):
    inv, client = inventory
    await inv.save(DRAFT, 0)

    async def delete(revision):
        return await request(client, "delete", equipment_id=DRAFT["id"], expected_revision=revision)

    assert "Archive" in (await delete(1))["error"]["message"]
    await inv.save(dict(DRAFT, archived=True), 1)
    assert "Revision conflict" in (await delete(1))["error"]["message"]
    assert (await delete(2))["success"]
    assert (await inv.store.async_load())["items"] == {}


def test_simulation_skips():
    cat = load_catalog()
    t = next(t for t in cat["templates"] if t["id"] == "ahu_heat")
    t["logic"] = ["ok", "port", "param"]
    basic = {"inputs": [], "outputs": [], "params": [], "label": "Test"}
    cat["blocks"].update(
        ok=basic,
        port=dict(basic, outputs=[{"type": "text"}]),
        param=dict(basic, params=[{"id": "gain", "kind": "number"}]),
    )
    out = template_sheet(cat, DRAFT, {"ok": {}}, "sim_unit")
    assert out["skipped"] == ["port", "param"]
    assert [b["type"] for b in out["blocks"]] == ["ok"]
    with pytest.raises(ValueError, match="^Parameter requires a value: gain$"):
        simulation_sheet(cat, "param", {}, {}, "sim_unit")
