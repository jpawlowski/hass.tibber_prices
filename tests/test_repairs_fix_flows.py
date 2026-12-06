"""Tests for the fixes of the repair issues: removing a home that's gone, confirming notices."""

import logging

import pytest
from pytest_homeassistant.common import MockConfigEntry, flush_store

from custom_components.tibber_prices.const import DOMAIN
from custom_components.tibber_prices.coordinator import repairs as runtime
from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter
from homeassistant.components.repairs import RepairsFlowManager, repairs_flow_manager
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

_LOG = TibberPricesLogAdapter(logging.getLogger(__name__), "[Test]")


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


async def _restart(issue_registry: ir.IssueRegistry) -> None:
    """Write the issue registry and load it again, as a restart of Home Assistant does."""
    await flush_store(issue_registry._store)  # noqa: SLF001 - the store the registry writes before a restart
    await issue_registry.async_load()


@pytest.mark.integration
async def test_an_issue_of_an_earlier_run_survives_the_restart(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """An outage still going on after a restart keeps its notice, and loses it once the API answers again."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    before = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    before._outage_since = dt_util.utcnow() - runtime.OUTAGE_REPAIR_DELAY  # noqa: SLF001 - an outage long enough to report
    await before.track_api_failure(dt_util.utcnow())
    issue_id = "api_outage_abc"

    await _restart(issue_registry)
    after = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.active

    await after.clear_api_failure_tracking()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.integration
async def test_an_issue_that_comes_back_inactive_is_reported_anew(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """A non-persistent issue comes back inactive after a restart and is shown again while its problem goes on."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    issue_id = "tomorrow_data_missing_abc"
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        config_entry_id="abc",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="tomorrow_data_missing",
    )

    await _restart(issue_registry)
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert not issue.active

    manager = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    await manager.check_tomorrow_data_availability(has_tomorrow_data=False, current_time=dt_util.now().replace(hour=20))
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.active


@pytest.mark.integration
async def test_an_ignored_issue_stays_ignored_across_a_restart(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """A restart does not bring back an issue the user ignored while its problem goes on."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    issue_id = "tomorrow_data_missing_abc"
    evening = dt_util.now().replace(hour=20)
    before = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    await before.check_tomorrow_data_availability(has_tomorrow_data=False, current_time=evening)
    ir.async_ignore_issue(hass, DOMAIN, issue_id, ignore=True)

    await _restart(issue_registry)
    after = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    await after.check_tomorrow_data_availability(has_tomorrow_data=False, current_time=evening)
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.dismissed_version is not None

    await after.check_tomorrow_data_availability(has_tomorrow_data=True, current_time=evening)
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.integration
async def test_a_leftover_issue_is_deleted_once_its_problem_is_gone(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """An inactive issue from before the restart goes once the problem is found solved, resetting its "ignore"."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    issue_id = "home_not_found_abc"
    before = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    await before.create_home_not_found_repair()

    await _restart(issue_registry)
    after = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None

    await after.clear_home_not_found_repair()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.integration
async def test_runtime_issues_go_with_their_entry(hass: HomeAssistant) -> None:
    """Issues are linked to the entry, so removing the entry removes them too."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="abc")
    entry.add_to_hass(hass)
    manager = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG)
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
    view = runtime.TibberPricesRepairManager(hass, "abc", "Home", _LOG, enabled=False)

    await view.check_tomorrow_data_availability(has_tomorrow_data=False, current_time=dt_util.now().replace(hour=20))

    assert ir.async_get(hass).async_get_issue(DOMAIN, "tomorrow_data_missing_abc") is None
