"""
Data lifecycle of one coordinator: what it records about its fetches, and the state derived from it.

The coordinator owns one `TibberPricesLifecycle` and reports every timer run and
fetch to it. The lifecycle sensor and diagnostics both read the state from here,
so there is exactly one computation of it.
"""

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from custom_components.tibber_prices.logic.subscription import PHASE_ENDED, PHASE_PENDING
from custom_components.tibber_prices.logic.time import as_utc

from .constants import TOMORROW_DATA_CHECK_HOUR, UPDATE_INTERVAL

if TYPE_CHECKING:
    from .core import TibberPricesDataUpdateCoordinator

FRESH_DATA_THRESHOLD_MINUTES = 5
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

        if self._is_fetching:
            return "refreshing"

        if coordinator.last_exception is not None:
            return "error"

        phase = coordinator.subscription_phase
        if phase == PHASE_PENDING:
            return "awaiting_subscription"
        if phase == PHASE_ENDED:
            return "subscription_ended"

        now_local = coordinator.time.as_local(coordinator.time.now())
        time_to_midnight = (coordinator.time.get_local_midnight(1) - now_local).total_seconds()
        if 0 < time_to_midnight <= TURNOVER_WARNING_SECONDS:
            return "turnover_pending"

        if now_local.hour >= TOMORROW_DATA_CHECK_HOUR and coordinator.needs_tomorrow_data():
            return "searching_tomorrow"

        if self._last_price_update:
            age = as_utc(now_local) - as_utc(self._last_price_update)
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

        now_local = coordinator.time.as_local(coordinator.time.now())
        last_run = self._last_coordinator_update

        if now_local.hour < TOMORROW_DATA_CHECK_HOUR:
            return self._first_run_at(coordinator.time.get_local_midnight(0), last_run)

        if coordinator.needs_tomorrow_data():
            if last_run is not None:
                return coordinator.time.as_local(last_run + UPDATE_INTERVAL)
            return now_local + UPDATE_INTERVAL

        return self._first_run_at(coordinator.time.get_local_midnight(1), last_run)

    def _first_run_at(self, midnight: datetime, last_run: datetime | None) -> datetime:
        """Return the first update timer run at or after 13:00 of the day starting at `midnight`."""
        day_13 = midnight.replace(hour=TOMORROW_DATA_CHECK_HOUR)
        if last_run is None:
            return day_13
        last_run_local = self._coordinator.time.as_local(last_run)
        return day_13.replace(minute=last_run_local.minute % 15, second=last_run_local.second)

    @property
    def api_calls_today(self) -> int:
        """Return the number of API calls made today, 0 before the first one of a new day."""
        if self._api_call_date != self._coordinator.time.now().date():
            return 0
        return self._api_calls
