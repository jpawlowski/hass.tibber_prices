"""Tests for script/.lib/seed_auth.py against Home Assistant's real auth store, in a throwaway config directory."""

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

LIB = Path(__file__).parents[1] / ".lib"


def _seed(config: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Run seed_auth.py with config as the Home Assistant config directory."""
    return subprocess.run(
        [sys.executable, str(LIB / "seed_auth.py")],
        env={**os.environ, "PYTHONPATH": str(LIB), "HA_CONFIG_DIR": str(config), **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _store(config: Path, key: str) -> dict:
    return json.loads((config / ".storage" / key).read_text(encoding="utf-8"))["data"]


@pytest.mark.unit
def test_a_fresh_config_gets_an_owner_a_password_and_a_token(tmp_path: Path) -> None:
    """script/ha works on a new instance without anyone completing the onboarding in a browser."""
    result = _seed(tmp_path, TZ="Europe/Berlin")

    assert result.returncode == 0, result.stdout + result.stderr
    users = [user for user in _store(tmp_path, "auth")["users"] if not user["system_generated"]]
    assert [(user["name"], user["is_owner"]) for user in users] == [("Developer", True)]
    assert [entry["username"] for entry in _store(tmp_path, "auth_provider.homeassistant")["users"]] == ["dev"]
    assert set(_store(tmp_path, "onboarding")["done"]) == {"user", "core_config", "analytics", "integration"}
    password = tmp_path / ".storage" / "dev_password"
    assert password.stat().st_mode & 0o777 == 0o600
    assert len(password.read_text(encoding="utf-8").strip()) >= 20
    assert (tmp_path / ".storage" / "dev_access_token").is_file()
    core = _store(tmp_path, "core.config")
    assert (core["time_zone"], core["country"]) == ("Europe/Berlin", "DE")


@pytest.mark.unit
@pytest.mark.parametrize(("tz", "country"), [("Europe/Berlin", "DE"), (":America/New_York", "US"), ("UTC", None)])
def test_the_location_step_follows_the_host_time_zone(
    monkeypatch: pytest.MonkeyPatch, tz: str, country: str | None
) -> None:
    """A fresh instance raises no "country not configured" repair when the machine's time zone names a country."""
    monkeypatch.syspath_prepend(str(LIB))
    seed_auth = importlib.import_module("seed_auth")
    monkeypatch.setenv("TZ", tz)

    time_zone = seed_auth.host_time_zone()

    assert (time_zone, seed_auth.country_of(time_zone)) == (tz.removeprefix(":"), country)


@pytest.mark.unit
def test_an_existing_user_is_never_joined_by_a_dev_account(tmp_path: Path) -> None:
    """A config directory someone onboarded keeps its accounts; only the token is minted for its owner."""
    assert _seed(tmp_path, HA_DEV_USER="alice").returncode == 0
    (tmp_path / ".storage" / "dev_access_token").unlink()

    result = _seed(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert [entry["username"] for entry in _store(tmp_path, "auth_provider.homeassistant")["users"]] == ["alice"]
    assert "Created the owner account" not in result.stdout


SYSTEM_USER = """
import asyncio
import seed_auth

async def main():
    hass = await seed_auth.load_hass()
    await hass.auth.async_create_system_user("Home Assistant Content")
    await hass.async_stop(force=True)

asyncio.run(main())
"""


@pytest.mark.unit
def test_a_started_but_never_onboarded_config_still_gets_an_owner(tmp_path: Path) -> None:
    """Home Assistant creates system users on its first start; they are no one who onboarded."""
    subprocess.run(
        [sys.executable, "-c", SYSTEM_USER],
        env={**os.environ, "PYTHONPATH": str(LIB), "HA_CONFIG_DIR": str(tmp_path)},
        check=True,
        timeout=120,
    )

    result = _seed(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert [entry["username"] for entry in _store(tmp_path, "auth_provider.homeassistant")["users"]] == ["dev"]


@pytest.mark.unit
def test_the_dev_account_can_be_turned_off(tmp_path: Path) -> None:
    """HA_DEV_USER=0 keeps the old behaviour: no account, so no token until someone onboards."""
    result = _seed(tmp_path, HA_DEV_USER="0")

    assert result.returncode == 11
    assert not (tmp_path / ".storage" / "dev_password").exists()
