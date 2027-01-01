"""UPS template: ESPHome code for a new ESP32-S3 and the operator page of the finished UPS.

The user adds the ESP32 to ESPHome first (Wi-Fi or Ethernet). The Builder prepares its own shared
packages and shows the includes to paste into the device's YAML. The user's device file is never
written or returned to the panel. Nothing is compiled or installed here.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

from . import ups_apc
from .catalog import ROOT
from .const import DOMAIN

TEMPLATE_ID = "ups_sdu500"
FOLDER = "bms_builder"
FIRMWARE = "solahd_sdu500.yaml"
NETWORKS = {"keep": None, "waveshare_eth": "waveshare_esp32_s3_eth.yaml"}
FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.ya?ml")
TOP = re.compile(r"^([A-Za-z_][\w.]*)\s*:(.*)$")
# What a device that was only added to ESPHome contains. Anything else means the ESP32 already
# has a program of its own (an air handler, a heat exchanger) and must not be touched.
BLANK_KEYS = frozenset(
    "substitutions esphome esp32 logger api ota wifi ethernet captive_portal psram packages "
    "network mdns improv_serial esp32_improv safe_mode preferences debug".split()
)
WIFI_KEYS = ("wifi", "captive_portal", "improv_serial", "esp32_improv")
# point tag -> object of the shared firmware
POINTS = {
    "INPUT_V": "sensor.input_voltage",
    "OUTPUT_V": "sensor.output_voltage",
    "INPUT_HZ": "sensor.input_frequency",
    "OUTPUT_HZ": "sensor.output_frequency",
    "OUTPUT_A": "sensor.output_current",
    "POWER_W": "sensor.active_power",
    "LOAD_PCT": "sensor.ups_load",
    "BATT_CHARGE": "sensor.battery_charge",
    "BATT_V": "sensor.battery_voltage",
    "UPS_TEMP": "sensor.temperature_provisional",
    "USB_LINK": "binary_sensor.usb_communication",
    "AC_PRESENT": "binary_sensor.ac_present",
    "ON_BATTERY": "binary_sensor.on_battery",
    "LOW_BATTERY": "binary_sensor.low_battery",
    "BATT_REPLACE": "binary_sensor.battery_replacement_required",
    "OVERLOAD": "binary_sensor.overload",
    "OVERTEMP": "binary_sensor.overtemperature",
    "INTERNAL_FAULT": "binary_sensor.internal_failure",
    "SHUTDOWN": "binary_sensor.shutdown_imminent",
    "LOW_TRANSFER": "sensor.low_transfer_voltage",
    "HIGH_TRANSFER": "sensor.high_transfer_voltage",
    "LOW_BATT_LIMIT": "sensor.low_battery_capacity_limit",
}
TOKEN = re.compile(r"@@([a-z_]+\.[a-z0-9_]+)@@")


# ---- ESPHome files ---------------------------------------------------------------------------


def blocks(text):
    """{top level key: (first line, end line, value on the same line)}, in file order."""
    out, last = {}, None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = TOP.match(line)
        if not m:
            continue
        if last:
            out[last] = (out[last][0], i, out[last][2])
        last = m.group(1).split(".")[0]
        if last in out:
            raise ValueError(f"The file has two '{last}:' sections")
        out[last] = (i, len(lines), m.group(2).strip())
    return out


def _value(text, found, block, key):
    """Plain value of ``key`` directly inside a top level block, substitutions resolved."""
    if block not in found:
        return ""
    start, end, _inline = found[block]
    for line in text.splitlines()[start + 1 : end]:
        m = re.match(rf"^\s+{key}\s*:\s*(.*?)\s*(?:#.*)?$", line)
        if m:
            value = m.group(1).strip("\"'")
            sub = re.fullmatch(r"\$\{?(\w+)\}?", value)
            if sub and block != "substitutions":
                return _value(text, found, "substitutions", sub.group(1))
            return value
    return ""


def inspect(filename, text):
    """What one ESPHome file is, and whether the UPS firmware can be added to it."""
    info = {"file": filename, "name": Path(filename).stem, "state": "blocked", "reason": ""}
    try:
        found = blocks(text)
    except ValueError as exc:
        return {**info, "reason": str(exc)}
    info["name"] = _value(text, found, "esphome", "name") or info["name"]
    info["label"] = _value(text, found, "esphome", "friendly_name") or info["name"]
    info["network"] = "ethernet" if "ethernet" in found else "wifi" if "wifi" in found else ""
    if f"{FOLDER}/{FIRMWARE}" in text:
        info["state"] = "installed"
        if f"{FOLDER}/{NETWORKS['waveshare_eth']}" in text:
            info["network"] = "ethernet"
        return info
    other = [k for k in found if k not in BLANK_KEYS]
    board = (
        _value(text, found, "esp32", "variant") + _value(text, found, "esp32", "board")
    ).lower()
    framework = re.search(r"^\s+type\s*:\s*[\"']?arduino", text, re.M)
    if "esphome" not in found or "esp32" not in found:
        info["reason"] = "It is not an ESP32 device"
    elif other:
        info["reason"] = "It already has its own program: " + ", ".join(other[:4])
    elif "s3" not in board:
        info["reason"] = "It is not an ESP32-S3. Other ESP32 chips cannot read the UPS by USB"
    elif framework:
        info["reason"] = "It uses the Arduino framework. Change it to esp-idf in ESPHome"
    elif "packages" in found and not _package_style(text, found):
        info["reason"] = "Its packages section is written in a way the Builder cannot extend"
    else:
        info["state"] = "ready"
    return info


def _package_style(text, found):
    """Indent of a 'packages:' mapping the include can be added to, or None."""
    start, end, inline = found["packages"]
    if inline and not inline.startswith("#"):
        return None
    for line in text.splitlines()[start + 1 : end]:
        if line.strip() and not line.lstrip().startswith("#"):
            m = re.match(r"^(\s+)[\w-]+\s*:", line)
            return m.group(1) if m else None
    return "  "


def instructions(filename, text, network="keep"):
    """Return only the manual includes and network instructions, never the user's YAML."""
    if network not in NETWORKS:
        raise ValueError("Unknown network option")
    info = inspect(filename, text)
    if info["state"] == "installed":
        return "", False, [], _names(text)
    if info["state"] != "ready":
        raise ValueError(info["reason"])
    found = blocks(text)
    includes = [("bms_ups", FIRMWARE)]
    remove = []
    if NETWORKS[network]:
        if "ethernet" in found:
            raise ValueError("The device already has an Ethernet section. Keep its network")
        includes.append(("bms_network", NETWORKS[network]))
        remove = [key for key in WIFI_KEYS if key in found]
    elif "wifi" not in found and "ethernet" not in found:
        raise ValueError("The device has no network section. Choose the Ethernet board")
    existing = "packages" in found
    indent = _package_style(text, found) if existing else "  "
    if existing:
        start, end, _inline = found["packages"]
        contents = text.splitlines()[start + 1 : end]
        for key, _name in includes:
            if any(re.match(rf"^{re.escape(indent)}{key}\s*:", line) for line in contents):
                raise ValueError(
                    f"The packages section already contains '{key}'. Resolve it in ESPHome"
                )
    lines = [f"{indent}{key}: !include {FOLDER}/{name}" for key, name in includes]
    if not existing:
        lines.insert(0, "packages:")
    return "\n".join(lines) + "\n", existing, remove, [name for _key, name in includes]


def _folder(hass):
    return Path(hass.config.path("esphome"))


def _read(folder, filename):
    if not FILENAME.fullmatch(filename) or filename.startswith("secrets."):
        raise ValueError("Not an ESPHome device file")
    path = folder / filename
    if path.is_symlink() or not path.is_file():
        raise ValueError("The ESPHome device file was not found")
    return path.read_bytes().decode("utf-8")


def list_devices(folder):
    if not folder.is_dir():
        raise ValueError("ESPHome was not found in this Home Assistant (no /config/esphome folder)")
    out = []
    for path in sorted(folder.iterdir()):
        if not FILENAME.fullmatch(path.name) or path.name.startswith("secrets."):
            continue
        try:
            out.append(inspect(path.name, _read(folder, path.name)))
        except (ValueError, OSError):
            continue
    order = {"ready": 0, "installed": 1, "blocked": 2}
    return sorted(out, key=lambda x: (order[x["state"]], x["name"]))


def _shared(folder, names):
    """Shared files that are missing or different from the ones of this Builder version."""
    out = {}
    for name in names:
        new = (ROOT / "esphome" / name).read_text(encoding="utf-8")
        path = folder / FOLDER / name
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError("The Builder package path must not be a symbolic link")
        old = path.read_text(encoding="utf-8") if path.is_file() else None
        if old != new:
            out[name] = (old, new)
    return out


def _names(after):
    return [n for n in (FIRMWARE, *filter(None, NETWORKS.values())) if f"{FOLDER}/{n}" in after]


def plan(folder, filename, network):
    before = _read(folder, filename)
    snippet, existing, remove, names = instructions(filename, before, network)
    shared = _shared(folder, names)
    users = [
        d["name"]
        for d in list_devices(folder)
        if d["state"] == "installed" and d["file"] != filename
    ]
    token = hashlib.sha256(
        json.dumps([filename, network, before, snippet, remove, sorted(shared.items())]).encode()
    ).hexdigest()
    return {
        "device": inspect(filename, before),
        "before": before,
        "snippet": snippet,
        "existing_packages": existing,
        "remove_sections": remove,
        "names": names,
        "shared": shared,
        "token": token,
        "others": users if any(old is not None for old, _new in shared.values()) else [],
    }


def _write(path, text):
    """Replace a file in one step, so ESPHome never reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".bms-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def apply(folder, filename, network, token):
    """Write only Builder-owned shared packages. Never edit the selected device file."""
    p = plan(folder, filename, network)
    if p["token"] != token:
        raise ValueError("The ESPHome file changed after the preview. Look at the preview again")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    saved = []

    def backup(name, text):
        path = folder / FOLDER / "backups" / f"{name}.{stamp}.bak"
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError("The Builder backup path must not be a symbolic link")
        _write(path, text)
        path.chmod(0o600)
        saved.append(f"{FOLDER}/backups/{path.name}")

    for name, (old, new) in p["shared"].items():
        if old is not None:
            backup(name, old)
        _write(folder / FOLDER / name, new)
    if _shared(folder, p["names"]):
        raise ValueError("The Builder packages could not be verified after writing")
    return saved


# ---- live entities ---------------------------------------------------------------------------


def _same(a, b):
    return slugify(str(a or "")) == slugify(str(b or ""))


def objects_of(hass, entries):
    """{'sensor.input_voltage': entity_id} from the names the firmware gave its entities."""
    return {
        f"{e.domain}.{slugify(e.original_name)}": e.entity_id
        for e in entries
        if e.platform == "esphome" and e.original_name and not e.disabled_by
    }


def live_objects(hass, name):
    """Entities of the ESPHome device with this node name, {} until it is added to HA."""
    registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries("esphome"):
        if _same(entry.data.get("device_name"), name):
            return objects_of(hass, er.async_entries_for_config_entry(registry, entry.entry_id))
    return {}


def record_objects(hass, record):
    """The same map, found from any entity the saved equipment is connected to."""
    registry = er.async_get(hass)
    for binding in record.get("bindings", {}).values():
        entity = registry.async_get(binding.get("entity_id") or "")
        if entity and entity.platform == "esphome" and entity.device_id:
            return objects_of(
                hass,
                er.async_entries_for_device(
                    registry, entity.device_id, include_disabled_entities=True
                ),
            )
    return {}


# ---- operator page ---------------------------------------------------------------------------


def _plain(text):
    """Text that goes inside the card's JavaScript template and its SVG."""
    clean = re.sub(r"[`\\$\[\]{}@]", "", str(text or ""))
    return html.escape(clean, quote=True).replace("&#x27;", "’")


def load_page():
    return (ROOT / "ups_page.json").read_text(encoding="utf-8")


def needed(page):
    return sorted(set(TOKEN.findall(page)))


def _has_control(card):
    return re.search(r"@@(?:number|select|button)\.", json.dumps(card)) is not None


def page_view(record, objects, writable, page, temp_unit="°F"):
    """The UPS page with this unit's entities, or None when the unit lacks some of them."""
    cards = json.loads(page)
    if not writable:
        # Same page without the cards that can change the UPS.
        kept = []
        for card in cards:
            if _has_control(card):
                card = {**card, "cards": [c for c in card["cards"] if not _has_control(c)]}
            elif card.get("cards") and card["cards"][0].get("type") == "markdown":
                continue
            kept.append(card)
        cards = kept
    text = json.dumps(cards, ensure_ascii=False)
    names = needed(text)
    if [n for n in names if n not in objects]:
        return None
    name, place = _plain(record["name"]), _plain(record.get("location"))
    load = re.sub(r"^\s*UPS[\s:_-]*", "", name, flags=re.I) or name
    table = json.dumps({n: objects[n] for n in names}, separators=(",", ":"))

    def quoted(value):
        return json.dumps(value, ensure_ascii=False)[1:-1]

    text = text.replace("@MAP@", quoted(table))
    text = text.replace("@NAME@", quoted(name)).replace("@TITLE@", quoted(name))
    text = text.replace("@LOAD@", quoted(load))
    text = text.replace("@TEMP_UNIT@", quoted(temp_unit))
    text = text.replace("@PLACE@", quoted(place + " · " if place else ""))
    text = TOKEN.sub(lambda m: objects[m.group(1)], text)
    return {
        "title": record["name"],
        "path": "overview",
        "type": "panel",
        "icon": "mdi:power-plug-battery",
        "background": "#0a1017",
        "cards": [{"type": "vertical-stack", "cards": json.loads(text)}],
    }


async def page_ready(hass):
    """The page uses four community cards; without them the standard page is generated."""
    data = hass.data.get("lovelace")
    resources = getattr(data, "resources", None)
    if resources is None and isinstance(data, dict):
        resources = data.get("resources")
    try:
        if not getattr(resources, "loaded", True):
            await resources.async_load()
        urls = " ".join(str(r.get("url", "")) for r in resources.async_items() or [])
    except Exception:  # no Lovelace resources (YAML mode, minimal setups)
        return False
    return all(x in urls for x in ("button-card", "card-mod", "layout-card", "apexcharts"))


async def dashboard_view(hass, record, writable):
    """(view, what the preview says about it) for a UPS, (None, None) for the standard page."""
    kind = record["template_id"]
    if kind not in (TEMPLATE_ID, ups_apc.TEMPLATE_ID) or not await page_ready(hass):
        return None, None
    unit = hass.config.units.temperature_unit
    if kind == ups_apc.TEMPLATE_ID:
        page = await hass.async_add_executor_job(ups_apc.load_page)
        objects = ups_apc.objects_of(hass, record)
        built = ups_apc.page_view(record, objects, writable, page, unit)
        if built is None:
            return None, None
        view, controls = built
        return view, {"kind": "apc", "settings": controls, "allowed": writable}
    page = await hass.async_add_executor_job(load_page)
    view = page_view(record, record_objects(hass, record), writable, page, unit)
    return view, None if view is None else {"settings": writable}


# ---- panel commands --------------------------------------------------------------------------


def _fail(connection, msg, exc):
    connection.send_error(msg["id"], "invalid", str(exc))


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/ups_devices"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ups_devices(hass, connection, msg):
    """ESPHome devices, and which of them can become a UPS. No file content is returned."""
    try:
        devices = await hass.async_add_executor_job(list_devices, _folder(hass))
        page = await hass.async_add_executor_job(load_page)
        for device in devices:
            objects = live_objects(hass, device["name"])
            missing = [n for n in needed(page) if n not in objects]
            device["live"] = bool(objects) and not missing
            device["bindings"] = (
                {t: objects[o] for t, o in POINTS.items()} if device["live"] else {}
            )
        connection.send_result(msg["id"], {"devices": devices})
    except (ValueError, OSError) as exc:
        _fail(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/ups_code_preview",
        vol.Required("file"): str,
        vol.Optional("network", default="keep"): vol.In(list(NETWORKS)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ups_code_preview(hass, connection, msg):
    """The manual includes and shared packages to prepare. Nothing is written."""
    try:
        p = await hass.async_add_executor_job(plan, _folder(hass), msg["file"], msg["network"])
        connection.send_result(
            msg["id"],
            {
                "file": msg["file"],
                "device": p["device"],
                "snippet": p["snippet"],
                "existing_packages": p["existing_packages"],
                "remove_sections": p["remove_sections"],
                "shared": [
                    {"file": f"{FOLDER}/{n}", "update": old is not None}
                    for n, (old, _new) in p["shared"].items()
                ],
                "others": p["others"],
                "token": p["token"],
                "changes": bool(p["snippet"] or p["shared"]),
            },
        )
    except (ValueError, OSError) as exc:
        _fail(connection, msg, exc)


@websocket_api.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/ups_code_apply",
        vol.Required("file"): str,
        vol.Optional("network", default="keep"): vol.In(list(NETWORKS)),
        vol.Required("token"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ups_code_apply(hass, connection, msg):
    """Prepare only the Builder-owned packages. Device editing and installation stay in ESPHome."""
    lock = hass.data[DOMAIN]["inventory"].lock
    try:
        async with lock:
            saved = await hass.async_add_executor_job(
                apply, _folder(hass), msg["file"], msg["network"], msg["token"]
            )
        connection.send_result(msg["id"], {"file": msg["file"], "backups": saved})
    except (ValueError, OSError) as exc:
        _fail(connection, msg, exc)


COMMANDS = (ws_ups_devices, ws_ups_code_preview, ws_ups_code_apply)
