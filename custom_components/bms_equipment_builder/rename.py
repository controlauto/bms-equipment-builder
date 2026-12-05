"""Edit a Home Assistant entity and carry an entity ID change through the configuration.

Home Assistant renames the entity (and moves its recorder history) but does not rewrite the
places that mention the old ID. ``preview`` lists every such place; ``apply`` renames the
entity and replaces the exact ID everywhere it can safely write:

- BMS Equipment Builder records (new revision each, recorded in the activity trail);
- storage-mode dashboards (saved through the Lovelace store);
- YAML: configuration.yaml, automations.yaml, scripts.yaml, scenes.yaml, packages/ and
  dashboards/ (each file is backed up next to itself first as ``*.bms-<time>.bak``), followed
  by reloading automations, scripts, scenes and template entities.

Places owned by other services (for example Node-RED flows or other integrations' storage)
are not edited; ``preview`` says where to look. Only the exact ID is replaced: ``sensor.a``
does not touch ``sensor.a_2``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import time

from homeassistant.helpers import entity_registry as er

ENTITY_ID = re.compile(r"[a-z_]+\.[a-z0-9_]+")
YAML_FILES = ("configuration.yaml", "automations.yaml", "scripts.yaml", "scenes.yaml")
YAML_DIRS = ("packages", "dashboards")
RELOADS = (
    ("automation", "reload"),
    ("script", "reload"),
    ("scene", "reload"),
    ("template", "reload"),
)


def pattern(old):
    return re.compile(r"(?<![A-Za-z0-9_.])" + re.escape(old) + r"(?![A-Za-z0-9_])")


def replace_in(obj, rx, new):
    """Deep copy of a JSON-like object with the exact entity ID replaced in every string."""
    if isinstance(obj, str):
        return rx.sub(new, obj)
    if isinstance(obj, list):
        return [replace_in(v, rx, new) for v in obj]
    if isinstance(obj, dict):
        return {replace_in(k, rx, new): replace_in(v, rx, new) for k, v in obj.items()}
    return copy.deepcopy(obj)


def count_in(obj, rx):
    return len(rx.findall(json.dumps(obj, ensure_ascii=False)))


def yaml_files(config_dir):
    root = Path(config_dir)
    files = [root / name for name in YAML_FILES if (root / name).is_file()]
    for sub in YAML_DIRS:
        base = root / sub
        if base.is_dir():
            files += sorted(p for p in base.rglob("*.yaml") if p.is_file())
    return files


def scan_files(config_dir, old):
    rx = pattern(old)
    hits = []
    for path in yaml_files(config_dir):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        n = len(rx.findall(text))
        if n:
            hits.append({"path": str(path.relative_to(config_dir)), "count": n})
    return hits


def rewrite_files(config_dir, old, new, paths):
    rx = pattern(old)
    stamp = time.strftime("%Y%m%d%H%M%S")
    done = []
    for rel in paths:
        path = Path(config_dir) / rel
        text = path.read_text(encoding="utf-8")
        updated, n = rx.subn(new, text)
        if not n:
            continue
        backup = path.with_name(f"{path.name}.bms-{stamp}.bak")
        backup.write_text(text, encoding="utf-8")
        path.write_text(updated, encoding="utf-8")
        done.append({"path": rel, "count": n, "backup": str(backup.relative_to(config_dir))})
    return done


def validate(hass, old, new_id=None):
    registry = er.async_get(hass)
    entry = registry.async_get(old)
    if entry is None:
        raise ValueError(
            "This entity has no unique ID in Home Assistant, so it cannot be renamed here. "
            "Rename it where it is defined (YAML or its integration)."
        )
    if new_id is not None:
        if not ENTITY_ID.fullmatch(new_id) or new_id.split(".")[0] != old.split(".")[0]:
            raise ValueError("New entity ID must keep the domain and use a-z, 0-9 and _")
        if new_id != old and (registry.async_get(new_id) or hass.states.get(new_id)):
            raise ValueError(f"{new_id} already exists")
    return entry


async def preview(hass, inventory, dashboards, old, new_id=None):
    """Where the old ID appears. dashboards: {url_path: (store, config)}."""
    validate(hass, old, new_id)
    rx = pattern(old)
    records = [
        {"id": r["id"], "name": r["name"], "count": count_in(r, rx)}
        for r in inventory.items.values()
        if count_in(r, rx)
    ]
    boards = [
        {"url_path": url, "count": count_in(config, rx)}
        for url, (_store, config) in dashboards.items()
        if count_in(config, rx)
    ]
    files = await hass.async_add_executor_job(scan_files, hass.config.path(), old)
    return {
        "entity_id": old,
        "new_entity_id": new_id,
        "records": records,
        "dashboards": boards,
        "files": files,
        "not_edited": [
            "Node-RED flows and other integrations' own storage (for example BAS Wire Sheet "
            "sheets) keep the old ID: update them in their own editors."
        ],
    }


async def apply(
    hass, inventory, dashboards, old, new_id=None, name=None, icon=None, user="unknown"
):
    """Rename the entity and replace the exact old ID everywhere listed by preview()."""
    validate(hass, old, new_id)
    registry = er.async_get(hass)
    changes = {}
    if name is not None:
        changes["name"] = name or None
    if icon is not None:
        changes["icon"] = icon or None
    renaming = bool(new_id and new_id != old)
    if renaming:
        changes["new_entity_id"] = new_id
    if not changes:
        raise ValueError("Nothing to change")
    report = await preview(hass, inventory, dashboards, old, new_id) if renaming else None
    registry.async_update_entity(old, **changes)
    result = {"entity_id": new_id if renaming else old, "renamed": renaming}
    if not renaming:
        inventory.record_event(f"entity {old} edited", "-", user)
        return result
    rx = pattern(old)
    saved = []
    for item in report["records"]:
        record = inventory.items[item["id"]]
        updated = replace_in(record, rx, new_id)
        await inventory.save(updated, record["revision"])
        inventory.record_event(f"entity renamed {old} → {new_id}", item["id"], user)
        saved.append(item["id"])
    boards = []
    for item in report["dashboards"]:
        store, config = dashboards[item["url_path"]]
        await store.async_save(replace_in(config, rx, new_id))
        boards.append(item["url_path"])
    files = await hass.async_add_executor_job(
        rewrite_files, hass.config.path(), old, new_id, [f["path"] for f in report["files"]]
    )
    reloaded = []
    if files:
        for domain, service in RELOADS:
            if hass.services.has_service(domain, service):
                await hass.services.async_call(domain, service, blocking=True)
                reloaded.append(domain)
    inventory.record_event(f"entity renamed {old} → {new_id}", "-", user)
    result.update(records=saved, dashboards=boards, files=files, reloaded=reloaded)
    result["restart_recommended"] = any(f["path"].startswith("packages") for f in files)
    return result
