"""Compare a found price window with starting right away, and turn consumption into costs."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from custom_components.tibber_prices.logic.charging.power_scheduler import energy_for_power
from custom_components.tibber_prices.logic.price_window import calculate_window_statistics

from .helpers import INTERVAL_MINUTES, async_fetch_service_intervals, floor_to_quarter_hour

if TYPE_CHECKING:
    from custom_components.tibber_prices.coordinator import TibberPricesDataUpdateCoordinator


def interval_loads_kwh(
    interval_count: int,
    energy_kwh: float | None,
    power_profile: list[int] | None,
) -> list[float] | None:
    """Return the consumption per interval, or None if the caller gave none."""
    if power_profile:
        return [energy_for_power(watts, INTERVAL_MINUTES) for watts in power_profile]
    if energy_kwh is not None:
        return [energy_kwh / interval_count] * interval_count
    return None


def intervals_cost(intervals: list[dict], loads: list[float]) -> float:
    """Return the cost of the intervals in base currency."""
    return sum(iv["total"] * load for iv, load in zip(intervals, loads, strict=True))


async def async_start_now_intervals(
    coordinator: TibberPricesDataUpdateCoordinator,
    price_info: list[dict],
    *,
    now: datetime,
    interval_count: int,
    service_label: str,
) -> list[dict] | None:
    """Return the intervals a run starting now would use, or None if prices are missing."""
    first = floor_to_quarter_hour(now)
    # Added in UTC: local wall-clock arithmetic is off by an hour across a DST change.
    first_utc = first.astimezone(UTC)
    end_utc = first_utc + timedelta(minutes=INTERVAL_MINUTES * interval_count)

    def _within(intervals: list[dict]) -> list[dict]:
        return [iv for iv in intervals if first_utc <= datetime.fromisoformat(str(iv["startsAt"])) < end_utc]

    covered = _within(price_info)
    if len(covered) != interval_count:
        fetched, _ = await async_fetch_service_intervals(
            coordinator,
            start_time=first,
            end_time=end_utc.astimezone(now.tzinfo),
            service_label=service_label,
        )
        covered = _within(fetched)
    return covered if len(covered) == interval_count else None


def compare_with_start_now(
    window: list[dict],
    start_now: list[dict],
    *,
    loads: list[float] | None,
    unit_factor: int,
) -> dict[str, float | str | None]:
    """Compare the found window with starting now; positive values mean the window is cheaper."""
    weights = loads or [1.0] * len(window)
    total_weight = sum(weights)
    now_cost = intervals_cost(start_now, weights)
    window_cost = intervals_cost(window, weights)
    difference = now_cost - window_cost

    result: dict[str, float | str | None] = {
        "start": str(start_now[0]["startsAt"]),
        "price_mean": calculate_window_statistics(start_now, unit_factor=unit_factor, round_decimals=4)["price_mean"],
        "price_difference": round(difference / total_weight * unit_factor, 4),
        "savings_percent": round(difference / now_cost * 100, 1) if now_cost > 0 else None,
    }
    if loads is not None:
        result["cost"] = round(now_cost, 4)
        result["savings"] = round(difference, 4)
    return result
