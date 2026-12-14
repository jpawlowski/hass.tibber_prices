"""The appliance blueprints are installed only on request; the others are imported by hand."""

from pathlib import Path

from pytest_homeassistant.common import async_mock_service

from custom_components.tibber_prices.utils.blueprints import (
    APPLIANCE_BLUEPRINTS,
    async_apply_selection,
    async_forget_blueprints,
    async_install_selected,
    async_load_selection,
    install_blueprints,
    remove_blueprints,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

SHIPPED = Path(__file__).parents[2] / "custom_components" / "tibber_prices" / "blueprints" / "automation"
PLUG = "appliance_smart_plug"
HC = "appliance_home_connect"


def _folder(tmp_path: Path) -> Path:
    return tmp_path / "blueprints" / "automation" / "tibber_prices"


def _names(tmp_path: Path) -> list[str]:
    return sorted(file.stem for file in _folder(tmp_path).iterdir())


def test_every_appliance_blueprint_can_be_selected_and_has_no_source_url() -> None:
    """Without a source URL nothing else offers to update them."""
    files = sorted(SHIPPED.glob("tibber_prices/appliance_*.yaml"))

    assert [file.stem for file in files] == list(APPLIANCE_BLUEPRINTS)
    assert not any("source_url" in file.read_text() for file in files)
    # Without the mark a file would be installed once and then never updated or removed.
    assert all(file.read_text().startswith("# Managed by the tibber_prices integration.\n") for file in files)


def test_only_the_selection_is_installed(tmp_path: Path) -> None:
    """Without one not even the folder appears."""
    assert not install_blueprints(str(tmp_path), [])
    assert not _folder(tmp_path).exists()

    assert install_blueprints(str(tmp_path), [PLUG])

    assert _names(tmp_path) == [PLUG]
    assert not install_blueprints(str(tmp_path), [PLUG])


def test_removal_takes_only_what_was_installed_and_is_not_kept(tmp_path: Path) -> None:
    """A copy under another name keeps the mark and is the user's all the same."""
    install_blueprints(str(tmp_path), APPLIANCE_BLUEPRINTS)
    (_folder(tmp_path) / "my_plug.yaml").write_bytes((_folder(tmp_path) / f"{PLUG}.yaml").read_bytes())
    (_folder(tmp_path) / "ev_charging.yaml").write_text("mine")

    remove_blueprints(str(tmp_path), [HC])

    assert _names(tmp_path) == [HC, "ev_charging", "my_plug"]


def test_a_file_the_integration_did_not_write_is_left_alone(tmp_path: Path) -> None:
    """Neither overwritten nor removed."""
    _folder(tmp_path).mkdir(parents=True)
    (_folder(tmp_path) / f"{PLUG}.yaml").write_text("mine")

    assert not install_blueprints(str(tmp_path), [PLUG])
    remove_blueprints(str(tmp_path), [])

    assert (_folder(tmp_path) / f"{PLUG}.yaml").read_text() == "mine"


async def test_a_disabled_automation_keeps_the_blueprints(hass: HomeAssistant, tmp_path: Path) -> None:
    """It is not loaded, so nothing tells which blueprint it uses."""
    hass.config.config_dir = str(tmp_path)
    await async_apply_selection(hass, [PLUG])
    er.async_get(hass).async_get_or_create(
        "automation", "automation", "washer", disabled_by=er.RegistryEntryDisabler.USER
    )

    await async_apply_selection(hass, [])

    assert _names(tmp_path) == [PLUG]


async def test_nothing_is_installed_by_default(hass: HomeAssistant, tmp_path: Path) -> None:
    """The blueprint folder belongs to the user until they ask."""
    hass.config.config_dir = str(tmp_path)

    assert not await async_install_selected(hass)
    assert not _folder(tmp_path).exists()


async def test_a_deselected_blueprint_stays_while_an_automation_uses_it(hass: HomeAssistant, tmp_path: Path) -> None:
    """Deleting it would break the automation."""
    hass.config.config_dir = str(tmp_path)
    await async_apply_selection(hass, [HC, PLUG])
    assert await async_load_selection(hass) == [HC, PLUG]

    # Without its inputs it stays unavailable, and still names its blueprint.
    assert await async_setup_component(
        hass, "automation", {"automation": {"alias": "a", "use_blueprint": {"path": f"tibber_prices/{PLUG}.yaml"}}}
    )
    reloads = async_mock_service(hass, "automation", "reload")
    await async_apply_selection(hass, [])

    assert _names(tmp_path) == [PLUG]
    assert len(reloads) == 1
    assert await async_load_selection(hass) == []


async def test_the_last_entry_takes_unused_blueprints_and_the_selection_with_it(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    """A new entry starts with nothing selected again."""
    hass.config.config_dir = str(tmp_path)
    await async_apply_selection(hass, [HC])

    await async_forget_blueprints(hass)

    assert not _folder(tmp_path).exists()
    assert await async_load_selection(hass) == []
