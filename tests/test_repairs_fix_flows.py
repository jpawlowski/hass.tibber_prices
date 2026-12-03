"""Tests for the fixes of the repair issues: removing a home that's gone, confirming notices."""

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator import repairs as runtime
from homeassistant.components.repairs import RepairsFlowManager, repairs_flow_manager
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

ISSUE_ID = "home_not_found_abc"


@pytest.fixture
async def flow_manager(hass: HomeAssistant) -> RepairsFlowManager:
    """Set up repairs and this integration, without an entry, and return the repairs flow manager."""
    assert await async_setup_component(hass, "repairs", {})
    assert await async_setup_component(hass, DOMAIN, {})
    manager = repairs_flow_manager(hass)
    assert manager is not None
    return manager


def _create_home_not_found_issue(hass: HomeAssistant) -> None:
    """Report the home of entry "abc" as gone, as the coordinator does."""
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_ID,
        data={"entry_id": "abc"},
        is_fixable=True,
        severity=ir.IssueSeverity.ERROR,
        translation_key="home_not_found",
        translation_placeholders={"home_name": "Home"},
    )


@pytest.mark.integration
async def test_home_not_found_is_fixed_by_removing_its_entry(
    hass: HomeAssistant, flow_manager: RepairsFlowManager, issue_registry: ir.IssueRegistry
) -> None:
    """Confirming "home not found" shows the home's name, then removes its entry and the issue."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    _create_home_not_found_issue(hass)

    result = await flow_manager.async_init(DOMAIN, context={"issue_id": ISSUE_ID})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm"
    assert result["description_placeholders"] == {"home_name": "Home"}

    result = await flow_manager.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hass.config_entries.async_get_entry("abc") is None
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.integration
async def test_home_not_found_tolerates_an_entry_already_removed(
    hass: HomeAssistant, flow_manager: RepairsFlowManager, issue_registry: ir.IssueRegistry
) -> None:
    """The fix still finishes, and clears the issue, when the entry went in the meantime."""
    _create_home_not_found_issue(hass)

    result = await flow_manager.async_init(DOMAIN, context={"issue_id": ISSUE_ID})
    result = await flow_manager.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.integration
async def test_notices_are_confirmed_without_side_effects(
    hass: HomeAssistant, flow_manager: RepairsFlowManager, issue_registry: ir.IssueRegistry
) -> None:
    """A notice only needs confirming; HA deletes it then and leaves the entry alone."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    issue_id = "period_day_price_unit_abc"
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        data={"entry_id": "abc"},
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="period_day_price_unit",
    )

    result = await flow_manager.async_init(DOMAIN, context={"issue_id": issue_id})
    assert result["type"] is FlowResultType.FORM
    result = await flow_manager.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hass.config_entries.async_get_entry("abc") is entry
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.integration
async def test_an_issue_of_an_earlier_run_survives_the_restart(hass: HomeAssistant) -> None:
    """An outage still going on after a restart keeps its notice, and loses it once the API answers again."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    before = runtime.TibberPricesRepairManager(hass, "abc", "Home")
    before._outage_since = dt_util.utcnow() - runtime.OUTAGE_REPAIR_DELAY  # noqa: SLF001 - an outage long enough to report
    await before.track_api_failure(dt_util.utcnow())
    issue_id = "api_outage_abc"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    after = runtime.TibberPricesRepairManager(hass, "abc", "Home")
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    await after.clear_api_failure_tracking()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.integration
async def test_runtime_issues_go_with_their_entry(hass: HomeAssistant) -> None:
    """Issues are linked to the entry, so removing the entry removes them too."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    manager = runtime.TibberPricesRepairManager(hass, "abc", "Home")
    await manager.check_tomorrow_data_availability(has_tomorrow_data=False, current_time=dt_util.now().replace(hour=20))
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "tomorrow_data_missing_abc")
    assert issue is not None
    assert issue.config_entry_id == "abc"

    await hass.config_entries.async_remove("abc")

    assert ir.async_get(hass).async_get_issue(DOMAIN, "tomorrow_data_missing_abc") is None


@pytest.mark.integration
async def test_time_travel_views_report_no_issues(hass: HomeAssistant) -> None:
    """A time-travel view shares its parent's entry ID: the live entry alone reports and clears issues."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    view = runtime.TibberPricesRepairManager(hass, "abc", "Home", enabled=False)

    await view.check_tomorrow_data_availability(has_tomorrow_data=False, current_time=dt_util.now().replace(hour=20))

    assert ir.async_get(hass).async_get_issue(DOMAIN, "tomorrow_data_missing_abc") is None
