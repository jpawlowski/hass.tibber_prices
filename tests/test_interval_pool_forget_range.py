"""Tests for dropping a range of intervals from the interval pool index."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from custom_components.tibber_prices.coordinator.interval_pool.manager import TibberPricesIntervalPool


def _pool_with_hourly_intervals() -> TibberPricesIntervalPool:
    """Create a pool holding one day of hourly intervals, so the lookup cannot rely on an interval length."""
    pool = TibberPricesIntervalPool(home_id="test_home_id", api=MagicMock())
    base = datetime(2025, 9, 29, 0, 0, tzinfo=UTC)
    intervals = [
        {"startsAt": (base + timedelta(hours=step)).isoformat(), "total": 0.20, "energy": 0.15, "tax": 0.05}
        for step in range(24)
    ]
    pool._add_intervals(intervals, base.isoformat())  # noqa: SLF001
    return pool


async def test_forget_range_removes_hourly_entries_from_an_off_grid_start() -> None:
    """Every indexed interval starting inside the range goes, whatever its length or the bounds' grid."""
    pool = _pool_with_hourly_intervals()
    start = datetime(2025, 9, 29, 9, 7, tzinfo=UTC)
    end = datetime(2025, 9, 29, 13, 0, tzinfo=UTC)

    removed = await pool.async_forget_range(start, end)

    assert removed == 3
    remaining = pool._index.keys_in_range("2025-09-29T00:00:00", "2025-09-30T00:00:00")  # noqa: SLF001
    assert len(remaining) == 21
    assert "2025-09-29T10:00:00" not in remaining
    assert "2025-09-29T13:00:00" in remaining
