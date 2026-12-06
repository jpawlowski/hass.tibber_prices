"""Number and switch entities move from the entry's unique ID to its entry ID, keeping their entity IDs."""

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.migrations import check_entity_migrations
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

HOME_ID = "home-123"
SUBENTRY_ID = "01JSUBENTRY"
NUMBER_KEY = "best_price_flex_override"
SWITCH_KEY = "peak_price_enable_relaxation_override"


def _entry(hass: HomeAssistant, unique_id: str | None = HOME_ID) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=unique_id,
        data={"home_id": HOME_ID},
        subentries_data=[
            ConfigSubentryData(
                data={},
                subentry_id=SUBENTRY_ID,
                subentry_type="time_travel",
                title="My House (7 days ago)",
                unique_id=None,
            )
        ],
    )
    entry.add_to_hass(hass)
    return entry


def _register(
    registry: er.EntityRegistry,
    entry: MockConfigEntry,
    domain: str,
    unique_id: str,
    object_id: str,
    subentry_id: str | None = None,
) -> str:
    return registry.async_get_or_create(
        domain,
        DOMAIN,
        unique_id,
        config_entry=entry,
        config_subentry_id=subentry_id,
        suggested_object_id=object_id,
    ).entity_id


def _unique_ids(registry: er.EntityRegistry, entry: MockConfigEntry) -> dict[str, str]:
    return {e.entity_id: e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}


@pytest.mark.integration
async def test_old_unique_ids_move_to_the_entry_id(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """
    Test the registry migration of live and view entities.

    Scenario: A home's number and switch entities, live and of a time-travel view, carry unique IDs
        built on the home ID; a sensor already uses the entry ID.
    Expected: The number and switch unique IDs start with the entry ID, keeping their entity IDs and the
        view scope; the sensor is untouched; a second run changes nothing.
    """
    entry = _entry(hass)
    number = _register(entity_registry, entry, "number", f"{HOME_ID}_{NUMBER_KEY}", "flex")
    switch = _register(entity_registry, entry, "switch", f"{HOME_ID}_{SWITCH_KEY}", "relax")
    view_number = _register(
        entity_registry, entry, "number", f"{HOME_ID}_{SUBENTRY_ID}_{NUMBER_KEY}", "view_flex", SUBENTRY_ID
    )
    sensor = _register(entity_registry, entry, "sensor", f"{entry.entry_id}_current_interval_price", "price")

    check_entity_migrations(hass, entry)

    expected = {
        number: f"{entry.entry_id}_{NUMBER_KEY}",
        switch: f"{entry.entry_id}_{SWITCH_KEY}",
        view_number: f"{entry.entry_id}_{SUBENTRY_ID}_{NUMBER_KEY}",
        sensor: f"{entry.entry_id}_current_interval_price",
    }
    assert _unique_ids(entity_registry, entry) == expected
    assert entity_registry.async_get(view_number).config_subentry_id == SUBENTRY_ID

    check_entity_migrations(hass, entry)

    assert _unique_ids(entity_registry, entry) == expected


@pytest.mark.integration
async def test_a_taken_unique_id_is_skipped(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """
    Test that the migration never collides with an existing unique ID.

    Scenario: Both the old and the new unique ID of a number entity are registered.
    Expected: Both entities stay as they were.
    """
    entry = _entry(hass)
    old = _register(entity_registry, entry, "number", f"{HOME_ID}_{NUMBER_KEY}", "old_flex")
    new = _register(entity_registry, entry, "number", f"{entry.entry_id}_{NUMBER_KEY}", "new_flex")

    check_entity_migrations(hass, entry)

    assert _unique_ids(entity_registry, entry) == {
        old: f"{HOME_ID}_{NUMBER_KEY}",
        new: f"{entry.entry_id}_{NUMBER_KEY}",
    }


@pytest.mark.integration
async def test_an_entry_without_unique_id_is_left_alone(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """
    Test an entry whose unique IDs were already built on the entry ID.

    Scenario: The entry has no unique ID, so its number entity was built on the entry ID.
    Expected: Nothing changes.
    """
    entry = _entry(hass, unique_id=None)
    number = _register(entity_registry, entry, "number", f"{entry.entry_id}_{NUMBER_KEY}", "flex")

    check_entity_migrations(hass, entry)

    assert _unique_ids(entity_registry, entry) == {number: f"{entry.entry_id}_{NUMBER_KEY}"}


@pytest.mark.integration
async def test_renamed_entity_keys_move_for_live_and_view_entities(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """A renamed key moves the unique ID of the live and the view entity and keeps their entity IDs."""
    entry = _entry(hass)
    live = _register(entity_registry, entry, "sensor", f"{entry.entry_id}_trend_change_in_minutes", "trend")
    view = _register(
        entity_registry,
        entry,
        "sensor",
        f"{entry.entry_id}_{SUBENTRY_ID}_trend_change_in_minutes",
        "view_trend",
        SUBENTRY_ID,
    )

    check_entity_migrations(hass, entry)

    assert _unique_ids(entity_registry, entry) == {
        live: f"{entry.entry_id}_next_price_trend_change_in",
        view: f"{entry.entry_id}_{SUBENTRY_ID}_next_price_trend_change_in",
    }


@pytest.mark.integration
async def test_renamed_entity_key_removes_the_old_entity_when_the_new_one_exists(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Where the entity under the new key already exists, the obsolete one is removed."""
    entry = _entry(hass)
    _register(entity_registry, entry, "sensor", f"{entry.entry_id}_trend_change_in_minutes", "old_trend")
    new = _register(entity_registry, entry, "sensor", f"{entry.entry_id}_next_price_trend_change_in", "new_trend")

    check_entity_migrations(hass, entry)

    assert _unique_ids(entity_registry, entry) == {new: f"{entry.entry_id}_next_price_trend_change_in"}
