"""
Install the appliance blueprints into the Home Assistant configuration.

Only the files matching `MANAGED_BLUEPRINTS` belong to the integration: they are
overwritten on every start, and removed with the last config entry. The other
blueprints in this repository are imported by hand, and nothing here touches
them or a file the user put into the same directory, a renamed copy of an
appliance blueprint included.
"""

from pathlib import Path

from custom_components.tibber_prices.const import DOMAIN, LOGGER

MANAGED_BLUEPRINTS = "appliance_*.yaml"

_SOURCE = Path(__file__).parent.parent / "blueprints" / "automation" / DOMAIN


def _target(config_dir: str) -> Path:
    return Path(config_dir) / "blueprints" / "automation" / DOMAIN


def _installed(target: Path) -> list[Path]:
    """Return the files this integration wrote: their source URL names them."""
    return [
        file
        for file in target.glob(MANAGED_BLUEPRINTS)
        if f"/blueprints/automation/{DOMAIN}/{file.name}\n".encode() in file.read_bytes()
    ]


def install_blueprints(config_dir: str) -> bool:
    """Bring the installed blueprints up to date and return whether a file changed."""
    target = _target(config_dir)
    shipped = {file.name: file.read_bytes() for file in _SOURCE.glob(MANAGED_BLUEPRINTS)}
    changed = False
    try:
        target.mkdir(parents=True, exist_ok=True)
        for name, content in shipped.items():
            file = target / name
            if not file.is_file() or file.read_bytes() != content:
                file.write_bytes(content)
                changed = True
        for file in _installed(target):
            if file.name not in shipped:
                file.unlink()
                changed = True
    except OSError as err:
        LOGGER.warning("Could not install the appliance blueprints into %s: %s", target, err)
    return changed


def remove_blueprints(config_dir: str) -> None:
    """Remove the installed blueprints, and their directory if nothing else is in it."""
    target = _target(config_dir)
    try:
        for file in _installed(target):
            file.unlink()
        if target.is_dir() and not any(target.iterdir()):
            target.rmdir()
    except OSError as err:
        LOGGER.warning("Could not remove the appliance blueprints from %s: %s", target, err)
