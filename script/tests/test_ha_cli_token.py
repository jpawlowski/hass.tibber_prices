"""Tests for which targets script/ha sends the seeded development token to."""

import importlib
from pathlib import Path
from types import ModuleType

import pytest

LIB = Path(__file__).parents[1] / ".lib"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """ha_cli.client with a made-up token file and no HA_TOKEN."""
    monkeypatch.syspath_prepend(str(LIB))
    module = importlib.import_module("ha_cli.client")
    token_file = tmp_path / "dev_access_token"
    token_file.write_text("seeded\n", encoding="utf-8")
    monkeypatch.setattr(module, "TOKEN_FILE", token_file)
    monkeypatch.delenv("HA_TOKEN", raising=False)
    return module


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8123", "http://localhost:8124", "http://LocalHost:8123", "http://[::1]:8123"],
)
def test_a_loopback_target_gets_the_seeded_token(client: ModuleType, url: str) -> None:
    """The local instance needs no setup."""
    assert client.read_token(url) == "seeded"


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.1.10:8123",
        "https://name-8123.app.github.dev",
        "http://localhost.example.com:8123",
        "http://127.0.0.1@example.com:8123",
        "http://example.com/127.0.0.1",
        "localhost:8123",
    ],
)
def test_any_other_target_does_not_get_it(client: ModuleType, url: str) -> None:
    """The development token never leaves this machine."""
    with pytest.raises(client.HaError, match="HA_TOKEN") as err:
        client.read_token(url)

    assert err.value.code == client.EXIT_AUTH


@pytest.mark.unit
def test_ha_token_is_used_for_a_remote_target(client: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """A token the developer names goes wherever they point."""
    monkeypatch.setenv("HA_TOKEN", " named ")

    assert client.read_token("http://192.168.1.10:8123") == "named"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("ha_url", "argv"),
    [
        ("http://192.0.2.1:8123", ["states"]),
        ("http://127.0.0.1:8123", ["--url", "http://192.0.2.1:8123", "states"]),
    ],
)
def test_the_command_checks_the_url_it_connects_to(
    client: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ha_url: str,
    argv: list[str],
) -> None:
    """Both HA_URL and --url, which overrides it, end in the hint before anything is sent."""
    monkeypatch.setenv("HA_URL", ha_url)
    cli = importlib.import_module("ha_cli.__main__")

    assert cli.main(argv) == client.EXIT_AUTH
    assert "set HA_TOKEN" in capsys.readouterr().err


@pytest.mark.unit
def test_token_metadata_needs_no_token(
    client: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`script/ha token` only reads a local file, so a remote HA_URL does not block it."""
    commands = importlib.import_module("ha_cli.commands")
    meta = tmp_path / "meta.json"
    meta.write_text('{"expires": "soon"}', encoding="utf-8")
    monkeypatch.setattr(commands, "META_FILE", meta)
    monkeypatch.setenv("HA_URL", "http://192.0.2.1:8123")
    cli = importlib.import_module("ha_cli.__main__")

    assert cli.main(["token"]) == client.EXIT_OK
    assert "soon" in capsys.readouterr().out
