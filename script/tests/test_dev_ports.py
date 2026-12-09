"""Tests for script/.lib/dev_ports.py and for how script/ha finds the instance, against real sockets."""

from collections.abc import Iterator
import fcntl
import importlib
import json
from pathlib import Path
import socket
import subprocess
import sys
from types import ModuleType

import pytest

LIB = Path(__file__).parents[1] / ".lib"


@pytest.fixture
def dev_ports(monkeypatch: pytest.MonkeyPatch, socket_enabled: None) -> ModuleType:
    """The module with free test ports as its defaults: a real instance may hold 8123 while the tests run."""
    monkeypatch.syspath_prepend(str(LIB))
    for variable in ("HA_PORT", "HA_DEBUGPY_PORT"):
        monkeypatch.delenv(variable, raising=False)
    module = importlib.import_module("dev_ports")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        base = probe.getsockname()[1]
    monkeypatch.setattr(module, "HTTP_PORT", base)
    return module


@pytest.fixture
def taken(socket_enabled: None) -> Iterator[socket.socket]:
    """A listener on the loopback address only, as a forwarded port is."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        yield server


def _config(tmp_path: Path, stable: int, pending: int | None = None) -> Path:
    (tmp_path / ".storage").mkdir()
    data = {
        "stable": {"server_port": stable, "cors_allowed_origins": ["*"], "error": None},
        "pending": None if pending is None else {"server_port": pending, "error": None},
        "yaml_migration_done": True,
    }
    (tmp_path / ".storage" / "http").write_text(json.dumps({"version": 3, "data": data}), encoding="utf-8")
    return tmp_path


def _data(config: Path) -> dict:
    return json.loads((config / ".storage" / "http").read_text(encoding="utf-8"))["data"]


@pytest.mark.unit
def test_a_loopback_listener_makes_a_port_taken(dev_ports: ModuleType, taken: socket.socket) -> None:
    """Binding 0.0.0.0 beside it succeeds on macOS, so the connection attempt has to find it."""
    assert not dev_ports.is_free(taken.getsockname()[1])


@pytest.mark.unit
def test_a_port_without_a_user_is_free(dev_ports: ModuleType) -> None:
    """What the other cases are measured against."""
    assert dev_ports.is_free(dev_ports.HTTP_PORT)


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "linux", reason="needs a second loopback address that no connection probes")
def test_a_listener_on_another_address_takes_the_port(dev_ports: ModuleType) -> None:
    """On Linux it keeps the wildcard from being bound, as one on a network interface does."""
    with socket.socket() as server:
        server.bind(("127.0.0.2", 0))
        server.listen()
        assert not dev_ports.is_free(server.getsockname()[1])


@pytest.mark.unit
def test_an_ipv6_loopback_listener_makes_a_port_taken(dev_ports: ModuleType) -> None:
    """Localhost may resolve to ::1, which the IPv4 bind does not see."""
    try:
        server = socket.create_server(("::1", 0), family=socket.AF_INET6)
    except OSError:
        pytest.skip("no IPv6 loopback")
    with server:
        assert not dev_ports.is_free(server.getsockname()[1])


@pytest.mark.unit
def test_a_taken_default_port_moves_on_and_returns_once_free(
    dev_ports: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, taken: socket.socket
) -> None:
    """The next free port is written into the store, and the default comes back with the next start."""
    busy = taken.getsockname()[1]
    monkeypatch.setattr(dev_ports, "HTTP_PORT", busy)
    config = _config(tmp_path, busy)

    port = dev_ports.http_port(config, fixed=False)

    assert port > busy
    assert _data(config)["stable"] == {"server_port": port, "cors_allowed_origins": ["*"], "error": None}
    taken.close()
    assert dev_ports.http_port(config, fixed=False) == busy
    assert _data(config)["stable"]["server_port"] == busy


@pytest.mark.unit
def test_a_requested_port_that_is_taken_ends_the_start(
    dev_ports: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, taken: socket.socket
) -> None:
    """HA_PORT never moves on, and a failed start leaves the store as it was."""
    config = _config(tmp_path, dev_ports.HTTP_PORT)
    monkeypatch.setenv("HA_PORT", str(taken.getsockname()[1]))

    with pytest.raises(dev_ports.PortError, match="in use"):
        dev_ports.http_port(config, fixed=False)

    assert _data(config)["stable"]["server_port"] == dev_ports.HTTP_PORT


@pytest.mark.unit
def test_a_fixed_default_port_that_is_taken_ends_the_start(
    dev_ports: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, taken: socket.socket
) -> None:
    """A dev container forwards one port, so another one would be unreachable from the host."""
    monkeypatch.setattr(dev_ports, "HTTP_PORT", taken.getsockname()[1])

    with pytest.raises(dev_ports.PortError, match="forwards only"):
        dev_ports.http_port(_config(tmp_path, taken.getsockname()[1]), fixed=True)


@pytest.mark.unit
def test_a_port_set_in_the_network_settings_is_never_replaced(
    dev_ports: ModuleType, tmp_path: Path, taken: socket.socket
) -> None:
    """It ends the start when taken instead of moving to another port."""
    config = _config(tmp_path, taken.getsockname()[1])

    with pytest.raises(dev_ports.PortError, match="Network"):
        dev_ports.http_port(config, fixed=False)


@pytest.mark.unit
def test_the_port_from_the_network_settings_comes_back_after_ha_port(
    dev_ports: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """HA_PORT holds for its run only, although it has to be written into the store."""
    own = dev_ports.first_free(dev_ports.HTTP_PORT + 1)
    other = dev_ports.first_free(own + 1)
    config = _config(tmp_path, own)
    monkeypatch.setenv("HA_PORT", str(other))
    assert dev_ports.http_port(config, fixed=False) == other
    assert _data(config)["stable"]["server_port"] == other

    monkeypatch.delenv("HA_PORT")

    assert dev_ports.http_port(config, fixed=False) == own
    assert _data(config)["stable"]["server_port"] == own


@pytest.mark.unit
def test_a_pending_config_gets_the_port_too(
    dev_ports: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Home Assistant starts with the pending config, and falls back to the stable one."""
    config = _config(tmp_path, dev_ports.HTTP_PORT, pending=dev_ports.HTTP_PORT)
    asked = dev_ports.first_free(dev_ports.HTTP_PORT + 1)
    monkeypatch.setenv("HA_PORT", str(asked))

    dev_ports.http_port(config, fixed=False)

    assert [_data(config)[slot]["server_port"] for slot in ("stable", "pending")] == [asked, asked]


@pytest.mark.unit
def test_the_store_of_a_running_instance_is_left_alone(dev_ports: ModuleType, tmp_path: Path) -> None:
    """Whoever holds the run lock would overwrite the store with what it has in memory."""
    config = _config(tmp_path, dev_ports.HTTP_PORT)

    with (config / ".ha_run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(dev_ports.PortError, match="already running"):
            dev_ports.http_port(config, fixed=False)


@pytest.mark.unit
def test_debugpy_moves_on_unless_a_port_is_asked_for(
    dev_ports: ModuleType, monkeypatch: pytest.MonkeyPatch, taken: socket.socket
) -> None:
    """The same rule as for the HTTP port."""
    busy = taken.getsockname()[1]
    monkeypatch.setattr(dev_ports, "DEBUGPY_PORT", busy)
    assert dev_ports.debugpy_port() > busy

    monkeypatch.setenv("HA_DEBUGPY_PORT", str(busy))

    with pytest.raises(dev_ports.PortError, match="in use"):
        dev_ports.debugpy_port()


@pytest.mark.unit
def test_script_ha_takes_ha_url_then_the_recorded_port_then_8123(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the record, script/ha would talk to whichever instance holds 8123."""
    monkeypatch.syspath_prepend(str(LIB))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HA_URL", raising=False)
    client = importlib.import_module("ha_cli.client")
    assert client.default_url() == "http://127.0.0.1:8123"

    (tmp_path / ".local").mkdir()
    (tmp_path / ".local" / "ha-develop.json").write_text('{"port": 8125}\n', encoding="utf-8")
    assert client.default_url() == "http://127.0.0.1:8125"

    monkeypatch.setenv("HA_URL", "http://homeassistant.test:8123")
    assert client.default_url() == "http://homeassistant.test:8123"


CODESPACE = {
    "CODESPACES": "true",
    "CODESPACE_NAME": "fuzzy-space",
    "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN": "app.github.dev",
}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("env", "url", "hint"),
    [
        ({}, "http://localhost:8124", ""),
        ({"REMOTE_CONTAINERS": "true"}, "http://localhost:8124", "Ports view"),
        (CODESPACE, "https://fuzzy-space-8124.app.github.dev", "Ports view"),
        ({"SSH_CONNECTION": "192.0.2.1 50000 192.0.2.2 22"}, "http://localhost:8124", "forwarded"),
    ],
)
def test_the_ui_address_fits_where_home_assistant_runs(
    system_path: str, env: dict[str, str], url: str, hint: str
) -> None:
    """script/develop and the dev container's greeting name an address a browser can open, never an IP address."""
    result = subprocess.run(
        ["bash", "-c", f'source "{LIB / "output.sh"}"; ha_ui_url 8124; echo; ha_ui_hint 8124'],
        env={"PATH": system_path, **env},
        capture_output=True,
        text=True,
        check=True,
    )
    lines = [*result.stdout.split("\n"), ""]

    assert lines[0] == url
    assert hint in lines[1] if hint else lines[1] == ""
    assert "192.0.2" not in result.stdout


@pytest.mark.unit
def test_a_rejected_token_without_a_local_instance_names_the_other_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rotating the token would be the wrong advice when another checkout's instance answered."""
    monkeypatch.syspath_prepend(str(LIB))
    client = importlib.import_module("ha_cli.client")
    instance = importlib.import_module("ha_cli.instance")
    monkeypatch.setattr(instance, "LOCK_FILE", tmp_path / ".ha_run.lock")

    assert "not running" in str(client.rejected_token("http://127.0.0.1:8123"))

    with (tmp_path / ".ha_run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert "--rotate" in str(client.rejected_token("http://127.0.0.1:8123"))


@pytest.mark.unit
def test_a_remote_instance_is_not_answered_with_starting_the_local_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """With HA_URL pointing elsewhere, script/develop fixes neither a refused connection nor a rejected token."""
    monkeypatch.syspath_prepend(str(LIB))
    client = importlib.import_module("ha_cli.client")
    url = "http://homeassistant.test:8123"

    assert "script/develop" not in str(client.unreachable(url))
    assert "HA_TOKEN" in str(client.rejected_token(url))
    assert "script/develop" not in str(client.rejected_token(url))
    assert "script/develop" in str(client.unreachable("http://127.0.0.1:8124"))
