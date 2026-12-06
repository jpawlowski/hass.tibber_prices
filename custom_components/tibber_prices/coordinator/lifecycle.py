"""
Data lifecycle of one coordinator: what it records about its fetches, and the state derived from it.

The coordinator owns one `TibberPricesLifecycle` and reports every timer run and
fetch to it. The lifecycle sensor and diagnostics both read the state from here,
so there is exactly one computation of it.
"""

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from custom_components.tibber_prices.utils.subscription import PHASE_ENDED, PHASE_PENDING

from .constants import UPDATE_INTERVAL

if TYPE_CHECKING:
    from .core import TibberPricesDataUpdateCoordinator

FRESH_DATA_THRESHOLD_MINUTES = 5
TOMORROW_CHECK_HOUR = 13
TURNOVER_WARNING_SECONDS = 900


class TibberPricesLifecycle:
    """Track the data lifecycle of one coordinator and derive its state."""

    def __init__(self, coordinator: TibberPricesDataUpdateCoordinator) -> None:
        """Start with nothing fetched yet."""
        self._coordinator = coordinator
        self._is_fetching = False
        self._last_price_update: datetime | None = None
        self._last_coordinator_update: datetime | None = None
        self._api_calls = 0
        self._api_call_date: date | None = None

    def record_timer_run(self, now: datetime) -> None:
        """Remember when the update timer ran; its offset predicts the next poll."""
        self._last_coordinator_update = now

    def start_fetch(self, now: datetime) -> None:
        """Mark a fetch as running, and start a new API call count on a new day."""
        if self._api_call_date != now.date():
            self._api_calls = 0
            self._api_call_date = now.date()
        self._is_fetching = True

    def end_fetch(self, now: datetime, *, fetched: bool) -> None:
        """Mark the fetch as over; `fetched` is True when the API delivered new prices."""
        self._is_fetching = False
        if fetched:
            self._last_price_update = now
            self._api_calls += 1

    def forget_price_update(self) -> None:
        """Forget the last price fetch, when the cache it filled is cleared."""
        self._last_price_update = None

    @property
    def is_fetching(self) -> bool:
        """Return True while price data is being fetched from the API."""
        return self._is_fetching

    @property
    def last_price_update(self) -> datetime | None:
        """Return when price data was last fetched from the API."""
        return self._last_price_update

    @property
    def last_coordinator_update(self) -> datetime | None:
        """Return when the update timer last ran."""
        return self._last_coordinator_update

    @property
    def api_calls(self) -> int:
        """Return the number of API calls counted on `api_call_date`."""
        return self._api_calls

    @property
    def api_call_date(self) -> date | None:
        """Return the date the API call counter belongs to."""
        return self._api_call_date

    @property
    def state(self) -> str:
        """
        Return the current data lifecycle state.

        In order of priority: `refreshing` while a fetch runs, `error` after a
        failed one, `awaiting_subscription` / `subscription_ended` outside the
        contract, `turnover_pending` in the last quarter hour of the day,
        `searching_tomorrow` from 13:00 while tomorrow is missing, `fresh` within
        five minutes of a fetch, and `cached` otherwise. `searching_tomorrow`
        outranks `fresh` so the state does not flicker during the search.
        """
        coordinator = self._coordinator
        current_time = coordinator.time.now()

        if self._is_fetching:
            return "refreshing"

        if coordinator.last_exception is not None:
            return "error"

        phase = coordinator.subscription_phase
        if phase == PHASE_PENDING:
            return "awaiting_subscription"
        if phase == PHASE_ENDED:
            return "subscription_ended"

        midnight = coordinator.time.as_local(current_time).replace(
            hour=0, minute=0, second=0, microsecond=0
        ) + timedelta(days=1)
        time_to_midnight = (midnight - coordinator.time.as_local(current_time)).total_seconds()
        if 0 < time_to_midnight <= TURNOVER_WARNING_SECONDS:
            return "turnover_pending"

        now_local = coordinator.time.as_local(current_time)
        if now_local.hour >= TOMORROW_CHECK_HOUR and coordinator.needs_tomorrow_data():
            return "searching_tomorrow"

        if self._last_price_update:
            age = current_time - self._last_price_update
            if age <= timedelta(minutes=FRESH_DATA_THRESHOLD_MINUTES):
                return "fresh"

        return "cached"

    @property
    def next_api_poll(self) -> datetime | None:
        """
        Return when the next poll for tomorrow's prices will run, or None outside the contract.

        The update timer runs every 15 minutes counted from the start of the
        integration, so its minute and second offset carry over: before 13:00
        it is the first run at or after 13:00 today, from 13:00 while tomorrow
        is missing the next run, and once tomorrow is there the first run at or
        after 13:00 tomorrow.
        """
        coordinator = self._coordinator

        if coordinator.subscription_phase in (PHASE_PENDING, PHASE_ENDED):
            return None

        current_time = coordinator.time.now()
        now_local = coordinator.time.as_local(current_time)
        tomorrow_missing = coordinator.needs_tomorrow_data()
        last_run = self._last_coordinator_update

        if now_local.hour < TOMORROW_CHECK_HOUR:
            if last_run is not None:
                last_run_local = coordinator.time.as_local(last_run)
                return now_local.replace(
                    hour=TOMORROW_CHECK_HOUR,
                    minute=last_run_local.minute % 15,
                    second=last_run_local.second,
                    microsecond=0,
                )
            return now_local.replace(hour=TOMORROW_CHECK_HOUR, minute=0, second=0, microsecond=0)

        if tomorrow_missing:
            if last_run is not None:
                return coordinator.time.as_local(last_run + UPDATE_INTERVAL)
            return now_local + UPDATE_INTERVAL

        tomorrow_midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        tomorrow_13 = tomorrow_midnight.replace(hour=TOMORROW_CHECK_HOUR, minute=0, second=0, microsecond=0)

        if last_run is not None:
            last_run_local = coordinator.time.as_local(last_run)
            candidate_time = tomorrow_13.replace(
                minute=last_run_local.minute % 15, second=last_run_local.second, microsecond=0
            )
            if candidate_time < tomorrow_13:
                candidate_time += UPDATE_INTERVAL
            return candidate_time

        return tomorrow_13

    @property
    def api_calls_today(self) -> int:
        """Return the number of API calls made today, 0 before the first one of a new day."""
        if self._api_call_date != self._coordinator.time.now().date():
            return 0
        return self._api_calls

    @property
    def tomorrow_available(self) -> bool:
        """Return True if tomorrow's prices are there."""
        return not self._coordinator.needs_tomorrow_data()
