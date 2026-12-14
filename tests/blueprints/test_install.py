"""The appliance blueprints come with the integration; the others are imported by hand."""

from pathlib import Path

from custom_components.tibber_prices.utils.blueprints import install_blueprints, remove_blueprints


def _folder(tmp_path: Path) -> Path:
    return tmp_path / "blueprints" / "automation" / "tibber_prices"


def test_only_the_appliance_blueprints_are_installed(tmp_path: Path) -> None:
    """Untested blueprints stay a manual import."""
    assert install_blueprints(str(tmp_path))

    assert sorted(file.name for file in _folder(tmp_path).iterdir()) == [
        "appliance_home_connect.yaml",
        "appliance_home_connect_alt.yaml",
        "appliance_home_connect_local.yaml",
        "appliance_smart_plug.yaml",
    ]
    assert not install_blueprints(str(tmp_path))


def test_an_update_replaces_its_own_files_and_keeps_the_rest(tmp_path: Path) -> None:
    """A file the user put into the folder survives, a dropped blueprint of ours does not."""
    install_blueprints(str(tmp_path))
    folder = _folder(tmp_path)
    (folder / "appliance_smart_plug.yaml").write_text("old")
    (folder / "appliance_gone.yaml").write_text(
        "source_url: https://example.org/blueprints/automation/tibber_prices/appliance_gone.yaml\n"
    )
    copy = (folder / "appliance_home_connect.yaml").read_text()
    (folder / "appliance_home_connect_mine.yaml").write_text(copy)
    (folder / "ev_charging.yaml").write_text("mine")

    assert install_blueprints(str(tmp_path))

    assert (folder / "appliance_smart_plug.yaml").read_text() != "old"
    assert not (folder / "appliance_gone.yaml").exists()
    assert (folder / "ev_charging.yaml").read_text() == "mine"
    assert (folder / "appliance_home_connect_mine.yaml").read_text() == copy


def test_removal_takes_only_what_was_installed(tmp_path: Path) -> None:
    """The folder stays as long as something of the user's is in it."""
    install_blueprints(str(tmp_path))
    (_folder(tmp_path) / "ev_charging.yaml").write_text("mine")

    remove_blueprints(str(tmp_path))

    assert [file.name for file in _folder(tmp_path).iterdir()] == ["ev_charging.yaml"]
