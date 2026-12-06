"""Tests for how the chart sensors build their response and report a failure."""

import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tibber_prices.const import DATA_CHART_CONFIG, DOMAIN
from custom_components.tibber_prices.sensor.chart_data import (
    build_chart_response,
    chart_data_params,
    get_chart_data_state,
)
from custom_components.tibber_prices.sensor.chart_metadata import chart_metadata_params, get_chart_metadata_state
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


def _loaded_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="My House", data={}, options={})
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    coordinator = SimpleNamespace(data={"priceInfo": [], "currency": "EUR"}, config_entry=entry, logger=_LOGGER)
    entry.runtime_data = SimpleNamespace(coordinator=coordinator, interval_pool=None, subentries={})
    return entry


def _set_config(hass: HomeAssistant, key: str, config: dict[str, Any]) -> None:
    hass.data.setdefault(DOMAIN, {})[key] = config


async def test_chart_data_ready_with_default_config(hass: HomeAssistant) -> None:
    """No YAML settings: the schema's defaults apply and the sensor becomes ready."""
    entry = _loaded_entry(hass)

    response, error = build_chart_response(hass, entry.runtime_data.coordinator, chart_data_params(hass, entry))

    assert error is None
    assert response == {"data": []}
    assert get_chart_data_state(response, error) == "ready"


@pytest.mark.parametrize(
    "config",
    [
        pytest.param({"resolution": "weekly"}, id="value-outside-schema"),
        pytest.param({"unknown_option": True}, id="unknown-key"),
        pytest.param({"level_filter": ["cheap"], "rating_level_filter": ["low"]}, id="conflicting-filters"),
    ],
)
async def test_chart_data_reports_invalid_config_as_error(hass: HomeAssistant, config: dict[str, Any]) -> None:
    """An invalid chart_export setting gives the error state instead of raising."""
    entry = _loaded_entry(hass)
    _set_config(hass, DATA_CHART_CONFIG, config)

    response, error = build_chart_response(hass, entry.runtime_data.coordinator, chart_data_params(hass, entry))

    assert response is None
    assert error
    assert get_chart_data_state(response, error) == "error"


async def test_chart_data_reports_unloaded_entry_as_error(hass: HomeAssistant) -> None:
    """An entry that is not loaded yet gives the error state instead of raising."""
    entry = MockConfigEntry(domain=DOMAIN, title="My House", data={}, options={})
    entry.add_to_hass(hass)
    coordinator = SimpleNamespace(logger=_LOGGER)

    response, error = build_chart_response(hass, coordinator, chart_data_params(hass, entry))  # type: ignore[arg-type] - Test stub.

    assert response is None
    assert error
    assert get_chart_data_state(response, error) == "error"


async def test_chart_metadata_ready_with_default_config(hass: HomeAssistant) -> None:
    """The metadata sensor asks for metadata only and becomes ready."""
    entry = _loaded_entry(hass)

    response, error = build_chart_response(hass, entry.runtime_data.coordinator, chart_metadata_params(entry))

    assert error is None
    assert response is not None
    assert "data" not in response
    assert get_chart_metadata_state(response, error) == "ready"


@pytest.mark.parametrize("error", [KeyError("startsAt"), TypeError("bad interval"), ValueError("bad price")])
async def test_chart_data_reports_unexpected_data_shape_as_error(hass: HomeAssistant, error: Exception) -> None:
    """Coordinator data the builder cannot read gives the error state instead of escaping the refresh task."""
    entry = _loaded_entry(hass)
    coordinator = entry.runtime_data.coordinator

    with patch("custom_components.tibber_prices.sensor.chart_data.build_chartdata_response", side_effect=error):
        response, message = build_chart_response(hass, coordinator, chart_data_params(hass, entry))

    assert response is None
    assert get_chart_data_state(response, message) == "error"
