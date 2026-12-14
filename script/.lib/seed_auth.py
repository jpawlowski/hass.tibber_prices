"""Mint, rotate, or revoke the development long-lived access token.

Gives local tooling — `script/ha` above all — authenticated access to the
development Home Assistant instance without a human creating a token in the UI.

The token is minted offline, by booting Home Assistant's own `AuthManager`
against the stopped config directory the way `homeassistant/scripts/auth.py`
does. Home Assistant writes `config/.storage/auth` itself, so the store schema,
the JWT claim set, and the file mode are its responsibility, not ours.

Home Assistant must be stopped. `AuthStore.async_load()` schedules an
unconditional save 300 seconds after boot that rewrites the whole store from
memory, so a token injected into a running instance is discarded without a
trace. This module holds Home Assistant's own `.ha_run.lock` for the whole
operation, which makes that race impossible in both directions.

A fresh config directory has no account to mint for. Unless `HA_DEV_USER=0`,
this module then creates the owner the onboarding would, through the same
calls (`HassAuthProvider.async_add_auth`, `AuthManager.async_create_user`,
`async_link_user`): user `dev` by default, with a random password written to
`config/.storage/dev_password`, and marks the onboarding steps done. The
onboarding's location step is filled from the machine this runs on: its time
zone (`TZ`, else `/etc/localtime`, else `/etc/timezone`, else UTC) and the country tzdata assigns that
zone. Only a zone with a country spares the "country not configured" repair; a
UTC host, as the dev container is by default, still gets it. A location stored
in `core.config` before the owner is created is left as it is. A config directory
that already has any user is never given another one.

Called by `script/setup/seed-auth`, which maps the exit codes below onto the
project's logging helpers.
"""

import argparse
import asyncio
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
import fcntl
from importlib.resources import files
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from typing import TYPE_CHECKING

from ha_cli.instance import CONFIG_DIR, LOCK_FILE

from homeassistant.auth import auth_manager_from_config
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.auth.models import TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN
from homeassistant.auth.providers.homeassistant import HassAuthProvider
from homeassistant.components.onboarding import STORAGE_KEY as ONBOARDING_KEY, STORAGE_VERSION as ONBOARDING_VERSION
from homeassistant.components.onboarding.const import STEPS as ONBOARDING_STEPS
from homeassistant.config_entries import ConfigEntries
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.core_config import ConfigSource
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from collections.abc import Generator

    from homeassistant.auth.models import User

# Exit codes — the contract with script/setup/seed-auth.
EXIT_MINTED = 0
EXIT_ERROR = 1
EXIT_STILL_VALID = 10
EXIT_NOT_ONBOARDED = 11
EXIT_HA_RUNNING = 12
EXIT_REVOKED = 13
EXIT_NOTHING_TO_REVOKE = 14

STORAGE_DIR = CONFIG_DIR / ".storage"
AUTH_STORE = STORAGE_DIR / "auth"
TOKEN_FILE = STORAGE_DIR / "dev_access_token"
META_FILE = STORAGE_DIR / "dev_access_token.json"
PASSWORD_FILE = STORAGE_DIR / "dev_password"
DEFAULT_DEV_USER = "dev"

DEFAULT_CLIENT_NAME = "blueprint-dev-cli"
DEFAULT_LIFESPAN_DAYS = 30
ROTATE_BEFORE_DAYS = 7


def write_private(path: Path, content: str) -> None:
    """Write content to path atomically, readable only by the owner."""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        tmp_path.chmod(0o600)
        tmp_path.replace(path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def token_is_usable() -> bool:
    """Return True when the stored token exists and is still worth keeping.

    The metadata alone is not enough: a token whose refresh token has been
    removed from the auth store — by `script/setup/reset`, by the UI, or by a
    restored config directory — authenticates nothing, so the refresh token id
    is checked against the store as well.
    """
    if not TOKEN_FILE.is_file() or not META_FILE.is_file():
        return False
    try:
        meta = json.loads(META_FILE.read_text(encoding="utf-8"))
        store = json.loads(AUTH_STORE.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return False

    known = {token["id"] for token in store["data"]["refresh_tokens"]}
    if meta.get("refresh_token_id") not in known:
        return False
    remaining = float(meta.get("expires_at", 0)) - datetime.now(UTC).timestamp()
    return remaining > ROTATE_BEFORE_DAYS * 86400


@contextmanager
def run_lock() -> Generator[bool]:
    """Hold Home Assistant's single-instance lock, yielding whether we got it.

    `homeassistant.runner.ensure_single_execution` takes the same `flock` on the
    same file, so holding it means Home Assistant cannot start underneath us,
    and failing to take it means Home Assistant is already running.
    """
    with LOCK_FILE.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


async def load_hass() -> HomeAssistant:
    """Boot the minimum of Home Assistant needed to reach the auth store.

    Mirrors `homeassistant/scripts/auth.py`: the device and entity registries
    are loaded because `AuthStore.async_load()` resolves user permissions
    against them.
    """
    hass = HomeAssistant(str(CONFIG_DIR.resolve()))
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    dr.async_setup(hass)
    await asyncio.gather(dr.async_load(hass), er.async_load(hass))
    hass.auth = await auth_manager_from_config(hass, [{"type": "homeassistant"}], [])
    return hass


async def pick_user(hass: HomeAssistant) -> User | None:
    """Return the account to mint for: the owner, else any active administrator.

    Never keyed on a user name — downstream repositories onboard under their own.
    """
    if (owner := await hass.auth.async_get_owner()) is not None:
        return owner
    for user in await hass.auth.async_get_users():
        if user.is_admin and not user.system_generated:
            return user
    return None


def host_time_zone() -> str:
    """Return the IANA name of this machine's time zone, or UTC when it has none.

    Blocking: reads /etc and may load a zone from disk, so it runs in the executor.
    """
    candidates = [os.environ.get("TZ", "").removeprefix(":")]
    localtime = Path("/etc/localtime")
    if localtime.is_symlink():
        candidates.append(str(localtime.readlink()).rpartition("zoneinfo/")[2])
    with suppress(OSError):
        candidates.append(Path("/etc/timezone").read_text(encoding="utf-8").strip())
    names = (name.removeprefix("posix/").removeprefix("right/") for name in candidates)
    return next((name for name in names if name and dt_util.get_time_zone(name)), "UTC")


def tzdata_text(name: str) -> str:
    """Return a text file of the tzdata the zones come from, or an empty string when there is none."""
    try:
        try:
            return files("tzdata.zoneinfo").joinpath(name).read_text(encoding="utf-8")
        except ModuleNotFoundError:
            return Path("/usr/share/zoneinfo", name).read_text(encoding="utf-8")
    except OSError:
        return ""


def country_of(time_zone: str) -> str | None:
    """Return the ISO 3166 country tzdata's zone.tab assigns to time_zone, if any.

    An alias such as US/Eastern is followed through the links in tzdata.zi. Blocking, like host_time_zone().
    """
    countries: dict[str, str] = {}
    for line in tzdata_text("zone.tab").splitlines():
        row = line.split("\t")
        if not line.startswith("#") and len(row) > 2:
            countries.setdefault(row[2], row[0])
    if time_zone in countries:
        return countries[time_zone]
    links = {
        fields[2]: fields[1]
        for fields in (line.split() for line in tzdata_text("tzdata.zi").splitlines())
        if len(fields) == 3 and fields[0] == "L"
    }
    seen = set()
    while time_zone not in countries and time_zone in links and time_zone not in seen:
        seen.add(time_zone)
        time_zone = links[time_zone]
    return countries.get(time_zone)


def host_location() -> tuple[str, str | None]:
    """Return this machine's time zone and the country it belongs to."""
    time_zone = host_time_zone()
    return time_zone, country_of(time_zone)


async def create_owner(hass: HomeAssistant, username: str) -> tuple[User, bool]:
    """Create the owner account the onboarding's user step would, and mark the onboarding done.

    Returns the user and whether the location came from this machine rather than a stored core.config.

    The password is random and lands only in PASSWORD_FILE: the instance may be reachable from the network.
    """
    provider = next(prv for prv in hass.auth.auth_providers if prv.type == "homeassistant")
    if not isinstance(provider, HassAuthProvider):
        msg = "Home Assistant's own auth provider is not loaded"
        raise TypeError(msg)
    await provider.async_initialize()
    password = secrets.token_urlsafe(18)
    await provider.async_add_auth(username, password)
    user = await hass.auth.async_create_user("Developer", group_ids=[GROUP_ID_ADMIN])
    await hass.auth.async_link_user(user, await provider.async_get_or_create_credentials({"username": username}))
    write_private(PASSWORD_FILE, password + "\n")
    await Store(hass, ONBOARDING_VERSION, ONBOARDING_KEY, private=True).async_save({"done": list(ONBOARDING_STEPS)})
    await asyncio.gather(hass.config.async_load(), ir.async_load(hass))
    if hass.config.config_source is ConfigSource.STORAGE:
        return user, False
    time_zone, country = await hass.async_add_executor_job(host_location)
    await hass.config.async_update(time_zone=time_zone, country=country)
    return user, True


async def run(client_name: str, lifespan_days: int, revoke: bool, dev_user: str | None) -> int:
    """Mint or revoke the token, then flush the auth store to disk."""
    hass = await load_hass()
    try:
        user = await pick_user(hass)
        created = None
        location_set = False
        users = await hass.auth.async_get_users()
        if user is None and not revoke and dev_user and all(other.system_generated for other in users):
            user, location_set = await create_owner(hass, dev_user)
            created = user
        if user is None:
            print("no active administrator account in the auth store")
            return EXIT_NOT_ONBOARDED

        removed = 0
        for token in list(user.refresh_tokens.values()):
            if token.client_name == client_name:
                hass.auth.async_remove_refresh_token(token)
                removed += 1

        if revoke:
            TOKEN_FILE.unlink(missing_ok=True)
            META_FILE.unlink(missing_ok=True)
            if not removed:
                print("no development token to revoke")
                return EXIT_NOTHING_TO_REVOKE
            print(f"Revoked the development token for {user.name}")
            return EXIT_REVOKED

        refresh_token = await hass.auth.async_create_refresh_token(
            user,
            client_name=client_name,
            token_type=TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN,
            access_token_expiration=timedelta(days=lifespan_days),
        )
        access_token = hass.auth.async_create_access_token(refresh_token)
        expires_at = datetime.now(UTC) + timedelta(days=lifespan_days)

        write_private(TOKEN_FILE, access_token)
        write_private(
            META_FILE,
            json.dumps(
                {
                    "refresh_token_id": refresh_token.id,
                    "client_name": client_name,
                    "user_id": user.id,
                    "user_name": user.name,
                    "created_at": refresh_token.created_at.isoformat(),
                    "expires_at": expires_at.timestamp(),
                    "expires_at_iso": expires_at.isoformat(),
                    "ha_version": HA_VERSION,
                },
                indent=2,
            )
            + "\n",
        )
        verb = "Rotated" if removed else "Minted"
        if created is not None:
            print(f"Created the owner account {dev_user} (password in {PASSWORD_FILE}) and skipped the onboarding")
            location = f"time zone {hass.config.time_zone} and country {hass.config.country or 'none'}"
            print(f"Set the {location}" if location_set else f"Kept the stored {location}")
        print(f"{verb} development token for {user.name}, valid until {expires_at:%Y-%m-%d %H:%M} UTC")
        return EXIT_MINTED
    finally:
        # A freshly constructed HomeAssistant sits in CoreState.not_running, and
        # async_stop() returns early in that state without firing
        # EVENT_HOMEASSISTANT_FINAL_WRITE — so the delayed save never lands and
        # the token is minted into memory only. force=True runs the full
        # shutdown and flushes the auth store.
        await hass.async_stop(force=True)


def main() -> int:
    """Parse arguments, apply the guards, and dispatch."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="rotate now, even if the token is still valid")
    parser.add_argument("--revoke", action="store_true", help="remove the token and its refresh token")
    args = parser.parse_args()

    dev_user = os.environ.get("HA_DEV_USER", DEFAULT_DEV_USER)
    dev_user = None if dev_user in {"", "0"} else dev_user
    if not AUTH_STORE.is_file() and dev_user is None:
        print("Home Assistant is not onboarded yet")
        return EXIT_NOT_ONBOARDED
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    client_name = os.environ.get("HA_DEV_TOKEN_CLIENT_NAME", DEFAULT_CLIENT_NAME)
    lifespan_days = int(os.environ.get("HA_DEV_TOKEN_DAYS", DEFAULT_LIFESPAN_DAYS))

    with run_lock() as acquired:
        if not acquired:
            print("Home Assistant is running")
            return EXIT_HA_RUNNING
        if not args.force and not args.revoke and token_is_usable():
            print("the development token is still valid")
            return EXIT_STILL_VALID
        try:
            return asyncio.run(run(client_name, lifespan_days, args.revoke, dev_user))
        except Exception as err:  # noqa: BLE001 — the caller decides how loud this is
            print(f"{type(err).__name__}: {err}")
            return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
