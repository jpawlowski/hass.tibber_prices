"""Tests for the script/ha commands that change config entries and subentries."""

import importlib
from pathlib import Path
from types import ModuleType
from typing import Any, Self

import pytest

LIB = Path(__file__).parents[1] / ".lib"
FLOW = "/api/config/config_entries/subentries/flow"
REMOTE = "http://homeassistant.test:8123"


class FakeHa:
    """An instance with one entry of our domain and one of another, recording every change."""

    def __init__(self, config_dir: str, *, uses_dev_token: bool) -> None:
        """Start with the given config directory, kind of token and one subentry."""
        self.url = REMOTE
        self.config_dir = config_dir
        self.uses_dev_token = uses_dev_token
        self.entries = [
            {"entry_id": "ours", "domain": "demo", "title": "Demo", "supported_subentry_types": {"zone": {}}},
            {"entry_id": "theirs", "domain": "hue", "title": "Hue", "supported_subentry_types": {}},
        ]
        self.subentries = [{"subentry_id": "sub1", "subentry_type": "zone", "title": "Garden", "unique_id": None}]
        self.changes: list[tuple[str, Any]] = []
        self.flow_result: dict[str, Any] = {"type": "form", "flow_id": "f1", "handler": ["ours", "zone"]}

    def __call__(self, *_args: object) -> Self:
        """Stand in for the HaClient constructor."""
        return self

    async def __aenter__(self) -> Self:
        """Open nothing."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Close nothing."""

    async def rest(
        self, method: str, path: str, *, payload: Any = None, params: dict[str, str] | None = None, **_kw: Any
    ) -> Any:
        """Answer the REST calls the commands make."""
        if method == "GET" and path == "/api/config/config_entries/entry":
            return [e for e in self.entries if not params or e["domain"] == params["domain"]]
        if method == "GET" and path == "/api/config":
            return {"config_dir": self.config_dir}
        if method == "GET" and path == f"{FLOW}/f1":
            return self.flow_result
        if method == "GET":
            raise importlib.import_module("ha_cli.client").HaError(f"not found: {path}", status=404)
        self.changes.append((f"{method} {path}", payload))
        return self.flow_result if path.startswith(FLOW) else {"require_restart": False}

    async def ws(self, command: str, **payload: Any) -> Any:
        """Answer the WebSocket calls the commands make."""
        if command == "config_entries/subentries/list":
            return self.subentries
        self.changes.append((command, payload))
        return None if command.endswith("/delete") else {"require_restart": False}


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """The command line, scoped to the domain `demo`, with tmp_path as this checkout."""
    monkeypatch.syspath_prepend(str(LIB))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INTEGRATION_DOMAIN", "demo")
    monkeypatch.setenv("HA_URL", REMOTE)
    monkeypatch.setenv("HA_TOKEN", "test")
    entries = importlib.import_module("ha_cli.entries")
    monkeypatch.setattr(entries, "CONFIG_DIR", tmp_path / "config")
    return importlib.import_module("ha_cli.__main__")


def connect(cli: ModuleType, monkeypatch: pytest.MonkeyPatch, config_dir: Path | str, *, dev_token: bool) -> FakeHa:
    """Put a fake instance behind the command line."""
    instance = FakeHa(str(config_dir), uses_dev_token=dev_token)
    monkeypatch.setattr(cli, "HaClient", instance)
    return instance


@pytest.fixture
def local(cli: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeHa:
    """This checkout's development instance."""
    return connect(cli, monkeypatch, tmp_path / "config", dev_token=True)


@pytest.fixture
def real(cli: ModuleType, monkeypatch: pytest.MonkeyPatch) -> FakeHa:
    """Someone's installation, reached through HA_URL with a token of its own."""
    return connect(cli, monkeypatch, "/config", dev_token=False)


@pytest.mark.unit
@pytest.mark.parametrize(("config_dir", "dev_token"), [("config", False), ("other-slot", True)])
def test_neither_the_path_nor_the_token_is_enough(
    cli: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, config_dir: str, dev_token: bool
) -> None:
    """Another container can share the path, another environment slot the token."""
    instance = connect(cli, monkeypatch, tmp_path / config_dir, dev_token=dev_token)

    assert cli.main(["delete"]) == 1
    assert instance.changes == []


@pytest.mark.unit
def test_only_the_seeded_token_counts_as_the_development_token(
    cli: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without a token file, nothing counts."""
    client = importlib.import_module("ha_cli.client")
    token_file = tmp_path / "dev_access_token"
    monkeypatch.setattr(client, "TOKEN_FILE", token_file)

    assert not client.HaClient(REMOTE, "seeded", 1).uses_dev_token
    token_file.write_text("seeded\n", encoding="utf-8")
    assert client.HaClient(REMOTE, "seeded", 1).uses_dev_token
    assert not client.HaClient(REMOTE, "other", 1).uses_dev_token


@pytest.mark.unit
@pytest.mark.parametrize(
    ("argv", "change"),
    [
        (["delete"], ("DELETE /api/config/config_entries/entry/ours", None)),
        (
            ["subentries", "delete", "sub1"],
            ("config_entries/subentries/delete", {"entry_id": "ours", "subentry_id": "sub1"}),
        ),
        (["disable"], ("config_entries/disable", {"entry_id": "ours", "disabled_by": "user"})),
        (["enable"], ("config_entries/disable", {"entry_id": "ours", "disabled_by": None})),
    ],
)
def test_the_development_instance_is_changed_without_a_flag(
    cli: ModuleType, local: FakeHa, argv: list[str], change: tuple[str, Any]
) -> None:
    """The default target is this integration's only entry."""
    assert cli.main(argv) == 0
    assert local.changes == [change]


@pytest.mark.unit
@pytest.mark.parametrize("argv", [["delete"], ["delete", "ours"], ["subentries", "delete", "sub1"]])
def test_another_instance_is_not_deleted_from_by_accident(
    cli: ModuleType, real: FakeHa, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """Without --real-instance nothing is sent and the hint names the flag."""
    assert cli.main(argv) == 1
    assert real.changes == []
    assert "--real-instance" in capsys.readouterr().err


@pytest.mark.unit
def test_real_instance_allows_the_deletion(cli: ModuleType, real: FakeHa) -> None:
    """The flag is the whole confirmation; nothing prompts."""
    assert cli.main(["delete", "--real-instance"]) == 0
    assert real.changes == [("DELETE /api/config/config_entries/entry/ours", None)]


@pytest.mark.unit
@pytest.mark.parametrize(
    "argv",
    [["delete", "theirs"], ["disable", "theirs"], ["enable", "theirs"], ["flow", "subentry", "--entry", "theirs"]],
)
def test_another_integrations_entry_needs_its_domain(
    cli: ModuleType, local: FakeHa, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """An entry id alone does not leave the scope of this integration."""
    assert cli.main(argv) == 1
    assert local.changes == []
    assert "--domain hue" in capsys.readouterr().err


@pytest.mark.unit
@pytest.mark.parametrize(
    ("argv", "payload"),
    [
        (["flow", "subentry"], {"handler": ["ours", "zone"]}),
        (["flow", "subentry", "zone"], {"handler": ["ours", "zone"]}),
        (["flow", "subentry", "--reconfigure", "sub1"], {"handler": ["ours", "zone"], "subentry_id": "sub1"}),
    ],
)
def test_a_subentry_flow_starts_with_entry_and_type(
    cli: ModuleType, local: FakeHa, argv: list[str], payload: dict[str, Any]
) -> None:
    """The type comes from the entry, or from the subentry being reconfigured."""
    assert cli.main(argv) == 0
    assert local.changes == [(f"POST {FLOW}", payload)]


@pytest.mark.unit
@pytest.mark.parametrize(
    "argv",
    [["flow", "subentry", "room"], ["flow", "subentry", "room", "--reconfigure", "sub1"]],
)
def test_a_wrong_subentry_type_is_refused(cli: ModuleType, local: FakeHa, argv: list[str]) -> None:
    """The refusal comes before Home Assistant answers with a bare 404."""
    assert cli.main(argv) == 1
    assert local.changes == []


@pytest.mark.unit
@pytest.mark.parametrize(
    "argv",
    [
        ["delete", ""],
        ["disable", ""],
        ["flow", "subentry", "--reconfigure", ""],
        ["flow", "start", "--reconfigure", ""],
    ],
)
def test_an_empty_id_is_not_the_default(cli: ModuleType, local: FakeHa, argv: list[str]) -> None:
    """An unset shell variable must not pick the only entry, or add instead of reconfigure."""
    assert cli.main(argv) == 1
    assert local.changes == []


@pytest.mark.unit
def test_a_type_is_passed_on_when_home_assistant_lists_none(cli: ModuleType, local: FakeHa) -> None:
    """An integration Home Assistant has not loaded yet reports no subentry types."""
    local.entries[0]["supported_subentry_types"] = {}

    assert cli.main(["flow", "subentry"]) == 1
    assert local.changes == []
    assert cli.main(["flow", "subentry", "zone"]) == 0
    assert local.changes == [(f"POST {FLOW}", {"handler": ["ours", "zone"]})]


@pytest.mark.unit
def test_a_running_subentry_flow_is_found_and_finished(
    cli: ModuleType, local: FakeHa, capsys: pytest.CaptureFixture[str]
) -> None:
    """`flow step` finds the subentry endpoint and reports what was created."""
    local.flow_result = {"type": "create_entry", "handler": ["ours", "zone"], "title": "Garden"}

    assert cli.main(["flow", "step", "f1", "name=Garden"]) == 0
    assert local.changes == [(f"POST {FLOW}/f1", {"name": "Garden"})]
    assert "created subentry Garden" in capsys.readouterr().out
