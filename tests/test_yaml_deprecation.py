"""The chart_export block in configuration.yaml still works, and asks the user to move to the action."""

import pytest

from custom_components.tibber_prices import DEPRECATED_YAML_ISSUE_ID
from custom_components.tibber_prices.const import DATA_CHART_CONFIG, DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component


@pytest.mark.integration
async def test_a_chart_export_block_raises_the_deprecation_notice(
    hass: HomeAssistant, issue_registry: ir.IssueRegistry
) -> None:
    """The block keeps working, a single day stays one value, and a repair notice points at the action."""
    assert await async_setup_component(
        hass, DOMAIN, {DOMAIN: {"chart_export": {"day": "today", "level_filter": "cheap"}}}
    )

    issue = issue_registry.async_get_issue(DOMAIN, DEPRECATED_YAML_ISSUE_ID)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert hass.data[DOMAIN][DATA_CHART_CONFIG] == {"day": ["today"], "level_filter": ["cheap"]}


@pytest.mark.integration
async def test_without_the_block_there_is_no_notice(hass: HomeAssistant, issue_registry: ir.IssueRegistry) -> None:
    """Removing the block clears a notice left from an earlier start."""
    ir.async_create_issue(
        hass,
        DOMAIN,
        DEPRECATED_YAML_ISSUE_ID,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=DEPRECATED_YAML_ISSUE_ID,
    )

    assert await async_setup_component(hass, DOMAIN, {})

    assert issue_registry.async_get_issue(DOMAIN, DEPRECATED_YAML_ISSUE_ID) is None
    assert hass.data[DOMAIN][DATA_CHART_CONFIG] == {}
