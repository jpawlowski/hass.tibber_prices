"""
Install the appliance blueprints the user selected into the Home Assistant configuration.

The selection is one setting for the whole installation, because there is one
blueprint folder. Only the four shipped file names carrying `_MARKER` belong to
the integration: the selected ones are overwritten on every start, a copy under
another name keeps the mark and is never touched. A blueprint that an automation
uses is never removed. The files have no `source_url`, so nothing else offers
to update them.
"""

import asyncio
from collections.abc import Collection
from pathlib import Path

from custom_components.tibber_prices.const import DOMAIN, LOGGER
from homeassistant.components.automation import automations_with_blueprint
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

APPLIANCE_BLUEPRINTS = (
    "appliance_home_connect",
    "appliance_home_connect_alt",
    "appliance_home_connect_local",
    "appliance_smart_plug",
)

_MARKER = b"# Managed by the tibber_prices integration.\n"
_SOURCE = Path(__file__).parent.parent / "blueprints" / "automation" / DOMAIN
_LOCK: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}_blueprints")


def _target(config_dir: str) -> Path:
    return Path(config_dir) / "blueprints" / "automation" / DOMAIN


def install_blueprints(config_dir: str, selected: Collection[str]) -> bool:
    """Write the selected blueprints and return whether a file changed."""
    target = _target(config_dir)
    changed = False
    try:
        for name in APPLIANCE_BLUEPRINTS:
            if name not in selected:
                continue
            content = (_SOURCE / f"{name}.yaml").read_bytes()
            file = target / f"{name}.yaml"
            current = file.read_bytes() if file.is_file() else None
            if current == content:
                continue
            if current is not None and not current.startswith(_MARKER):
                LOGGER.warning("Not overwriting %s: it was not written by this integration", file)
                continue
            target.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
            changed = True
    except OSError as err:
        LOGGER.warning("Could not install the appliance blueprints into %s: %s", target, err)
    return changed


def remove_blueprints(config_dir: str, keep: Collection[str]) -> bool:
    """Remove the installed blueprints not in `keep` and return whether a file went."""
    target = _target(config_dir)
    changed = False
    try:
        for name in APPLIANCE_BLUEPRINTS:
            file = target / f"{name}.yaml"
            if name not in keep and file.is_file() and file.read_bytes().startswith(_MARKER):
                file.unlink()
                changed = True
        if target.is_dir() and not any(target.iterdir()):
            target.rmdir()
    except OSError as err:
        LOGGER.warning("Could not remove the appliance blueprints from %s: %s", target, err)
    return changed


def _store(hass: HomeAssistant) -> Store[dict[str, list[str]]]:
    return Store(hass, 1, f"{DOMAIN}.blueprints")


def _in_use(hass: HomeAssistant) -> set[str]:
    # A disabled automation is not loaded, so which blueprint it uses is unknown: keep all.
    if any(entry.domain == "automation" and entry.disabled for entry in er.async_get(hass).entities.values()):
        return set(APPLIANCE_BLUEPRINTS)
    return {name for name in APPLIANCE_BLUEPRINTS if automations_with_blueprint(hass, f"{DOMAIN}/{name}.yaml")}


async def async_reload_automations(hass: HomeAssistant) -> None:
    """Make automations that use an updated blueprint read it again."""
    if hass.services.has_service("automation", "reload"):
        await hass.services.async_call("automation", "reload")


async def async_load_selection(hass: HomeAssistant) -> list[str]:
    """Return the blueprints the user wants installed; none by default."""
    data = await _store(hass).async_load()
    return data["selected"] if data else []


async def async_install_selected(hass: HomeAssistant) -> bool:
    """Bring the selected blueprints up to date and return whether a file changed."""
    selected = await async_load_selection(hass)
    return await hass.async_add_executor_job(install_blueprints, hass.config.config_dir, selected)


async def async_apply_selection(hass: HomeAssistant, selected: list[str]) -> None:
    """Save the selection, install what is new and remove what nothing uses anymore."""
    # Two homes' options flows share the folder: one selection at a time.
    async with hass.data.setdefault(_LOCK, asyncio.Lock()):
        await _store(hass).async_save({"selected": selected})
        written = await hass.async_add_executor_job(install_blueprints, hass.config.config_dir, selected)
        keep = {*selected, *_in_use(hass)}
        removed = await hass.async_add_executor_job(remove_blueprints, hass.config.config_dir, keep)
    # Also after a removal: Home Assistant keeps a loaded blueprint until then.
    if written or removed:
        await async_reload_automations(hass)


async def async_forget_blueprints(hass: HomeAssistant) -> None:
    """Remove what nothing uses, and the selection, together with the last config entry."""
    removed = await hass.async_add_executor_job(remove_blueprints, hass.config.config_dir, _in_use(hass))
    await _store(hass).async_remove()
    if removed:
        await async_reload_automations(hass)
