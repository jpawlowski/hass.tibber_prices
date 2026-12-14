"""The pure logic package keeps the documented logger names and converts times without Home Assistant."""

from datetime import UTC, datetime, timedelta
import importlib
import logging
from zoneinfo import ZoneInfo

import pytest

from custom_components.tibber_prices.logic.period_handlers.loggers import get_logger
from custom_components.tibber_prices.logic.time import as_utc, shift_real_time

BERLIN = ZoneInfo("Europe/Berlin")


@pytest.mark.parametrize("module", ["relaxation", "period_building", "outlier_filtering", "period_overlap", "core"])
def test_period_loggers_keep_the_configured_names(module: str) -> None:
    """Users set these names in configuration.yaml, so the move to logic/ must not rename them."""
    importlib.import_module(f"custom_components.tibber_prices.logic.period_handlers.{module}")
    name = f"custom_components.tibber_prices.coordinator.period_handlers.{module}"
    assert name in logging.Logger.manager.loggerDict
    assert f"custom_components.tibber_prices.logic.period_handlers.{module}" not in logging.Logger.manager.loggerDict


def test_get_logger_uses_the_last_module_segment() -> None:
    """The logger name follows the module, whatever package it sits in."""
    assert get_logger("a.b.core").name == "custom_components.tibber_prices.coordinator.period_handlers.core"


def test_as_utc_keeps_the_instant() -> None:
    """A Berlin summer time converts to two hours earlier in UTC."""
    moment = datetime(2026, 7, 1, 12, 0, tzinfo=BERLIN)
    assert as_utc(moment) == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


def test_shift_real_time_steps_through_the_repeated_hour() -> None:
    """A quarter hour after the first 02:45 on the fall-back night ends at the second 02:00, not 03:00."""
    first_0245 = datetime(2026, 10, 25, 2, 45, tzinfo=BERLIN, fold=0)
    shifted = shift_real_time(first_0245, timedelta(minutes=15))
    assert as_utc(shifted) - as_utc(first_0245) == timedelta(minutes=15)
    assert shifted.hour == 2
