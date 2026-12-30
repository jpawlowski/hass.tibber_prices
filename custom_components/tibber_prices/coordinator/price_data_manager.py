"""
Price data management for the coordinator.

This module manages all price-related data for the Tibber Prices integration:

**User Data** (fetched directly via API):
- Home metadata (name, address, timezone)
- Account info (subscription status)
- Currency settings
- Refreshed daily (24h interval)

**Price Data** (fetched via IntervalPool):
- Quarter-hourly price intervals
- Yesterday/today/tomorrow coverage
- The IntervalPool handles actual API fetching, deduplication, and caching
- This manager coordinates the data flow and user data refresh

Data flow:
    Tibber API → IntervalPool → PriceDataManager → Coordinator → Sensors
                     ↑                  ↓
              (actual fetching)   (orchestration + user data)

Note: Price data is NOT cached in this module - IntervalPool is the single
source of truth. This module only caches user_data for daily refresh cycle.
"""

from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from custom_components.tibber_prices.api import (
    TibberPricesApiClientAuthenticationError,
    TibberPricesApiClientError,
    TibberPricesApiClientRateLimitError,
    TibberPricesApiClientTransientError,
    TibberPricesApiClientUnreachableError,
)
from custom_components.tibber_prices.const import DOMAIN, get_default_currency_for_home
from custom_components.tibber_prices.logic.subscription import (
    PHASE_ACTIVE,
    PHASE_ENDED,
    PHASE_PENDING,
    find_subscription,
    get_subscription_phase,
    has_no_price_yet,
)
from custom_components.tibber_prices.logic.time import as_utc
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.redact import partial_redact
from homeassistant.helpers.update_coordinator import UpdateFailed, UpdateFailedUnreachable
from homeassistant.util import dt as dt_util

from . import cache, helpers
from .constants import RATE_LIMIT_MIN_RETRY_AFTER, TOMORROW_DATA_CHECK_HOUR, UPDATE_INTERVAL

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from custom_components.tibber_prices.api import TibberPricesApiClient
    from custom_components.tibber_prices.coordinator.interval_pool import TibberPricesIntervalPool
    from custom_components.tibber_prices.utils.log_adapter import TibberPricesLogAdapter

    from .time_service import TibberPricesTimeService

_LOGGER = logging.getLogger(__name__)

# While a contract awaits the market, its switch to "running" (and the prices that
# come with it) is looked for hourly, not once a day
PENDING_USER_UPDATE_INTERVAL = timedelta(hours=1)

# Tibber can leave out a home for a while, e.g. during maintenance. Only a home missing from every
# answer for this long counts as removed from the account
HOME_MISSING_GRACE = timedelta(hours=6)
# A home that counts as removed is looked for hourly, so it soon has prices again once it is back
MISSING_HOME_UPDATE_INTERVAL = timedelta(hours=1)


def bounded_retry_after(error: Exception) -> float | None:
    """
    Return the seconds the coordinator waits after a rate limit, or None for the usual interval.

    Tibber's own value is kept between RATE_LIMIT_MIN_RETRY_AFTER and the update
    interval, so a zero does not poll in a loop and a huge value does not stop polling.
    """
    if not isinstance(error, TibberPricesApiClientRateLimitError) or error.retry_after is None:
        return None
    return float(min(max(error.retry_after, RATE_LIMIT_MIN_RETRY_AFTER), UPDATE_INTERVAL.total_seconds()))


def _failure_level(error: Exception) -> int:
    """Return the log level for a failed fetch that falls back to cached data: info when Tibber did not answer."""
    return logging.INFO if isinstance(error, TibberPricesApiClientUnreachableError) else logging.WARNING


class TibberPricesPriceDataManager:
    """
    Manages price and user data for the coordinator.

    Responsibilities:
    - User data: Fetches directly via API, validates, caches with persistence
    - Price data: Coordinates with IntervalPool (which does actual API fetching)
    - Cache management: Loads/stores both data types to HA persistent storage
    - Update decisions: Determines when fresh data is needed

    Note: Despite the name, this class does NOT do the actual price fetching.
    The IntervalPool handles API calls, deduplication, and interval management.
    This class orchestrates WHEN to fetch and processes the results.
    """

    def __init__(
        self,
        *,
        api: TibberPricesApiClient,
        store: Any,
        log: TibberPricesLogAdapter,
        user_update_interval: timedelta,
        time: TibberPricesTimeService,
        home_id: str,
        interval_pool: TibberPricesIntervalPool,
        historical: bool = False,
    ) -> None:
        """
        Initialize the price data manager.

        Args:
            api: API client for direct requests (user data only).
            store: Home Assistant storage for persistence.
            log: Logger of the coordinator, carrying the prefix of its home and view.
            user_update_interval: How often to refresh user data (default: 1 day).
            time: TimeService for time operations.
            home_id: Home ID this manager is responsible for.
            interval_pool: IntervalPool for price data (handles actual fetching).
            historical: True for a time-travel view. Its whole window lies in the
                past, so the "wait until 13:00 for tomorrow" throttling does not
                apply - that data was published long ago.

        """
        self.api = api
        self._store = store
        self._log = log.for_logger(_LOGGER)
        self._user_update_interval = user_update_interval
        self.time: TibberPricesTimeService = time
        self.home_id = home_id
        self._interval_pool = interval_pool
        self._historical = historical

        # Cached data (user data only - price data is in IntervalPool)
        self._cached_user_data: dict[str, Any] | None = None
        self._last_user_update: datetime | None = None
        self._home_missing_since: datetime | None = None
        self._subscription_source: dict[str, Any] | None = None
        self._subscription: dict[str, Any] | None = None
        interval_pool.set_user_data_source(lambda: self._cached_user_data)

    def _phase_of(self, subscription: dict[str, Any] | None) -> str:
        """
        Return the phase of a subscription at the real current time.

        Real time on purpose: the clock of an ended subscription is held on its
        last day, so ``self.time`` can never tell that the end has passed. A
        time-travel view shows the past of a running contract and has no phases.
        """
        if self._historical:
            return PHASE_ACTIVE
        return get_subscription_phase(subscription, dt_util.now())

    def _has_no_price_yet(self, subscription: dict[str, Any] | None) -> bool:
        """Return True if no current price is to be expected (see logic.subscription.has_no_price_yet)."""
        return not self._historical and has_no_price_yet(subscription, dt_util.now())

    @property
    def subscription(self) -> dict[str, Any] | None:
        """Return the cached subscription, looked up once per copy of the user data."""
        if self._subscription_source is not self._cached_user_data:
            self._subscription_source = self._cached_user_data
            self._subscription = find_subscription(self._cached_user_data, self.home_id)
        return self._subscription

    @property
    def subscription_phase(self) -> str:
        """Return the phase (pending, active, ended) of the cached subscription."""
        return self._phase_of(self.subscription)

    @property
    def home_missing(self) -> bool:
        """Return True if the cached account no longer has this home."""
        return not self._check_home_exists(self.home_id)

    async def load_cache(self) -> None:
        """Load cached user data from storage (price data is in IntervalPool)."""
        cache_data = await cache.load_cache(self._store, self._log, time=self.time)

        self._cached_user_data = cache_data.user_data
        self._last_user_update = cache_data.last_user_update

    def clear_user_data(self) -> None:
        """Forget the cached user data in memory."""
        self._cached_user_data = None
        self._last_user_update = None

    async def refresh_user_data(self, current_time: datetime) -> dict[str, Any]:
        """
        Fetch user data now, whatever its age, and cache it.

        Returns:
            The fetched user data.

        Raises:
            TibberPricesApiClientError: If the user data cannot be fetched.

        """
        user_data = await self.api.async_get_viewer_details()
        self._cached_user_data = user_data
        self._last_user_update = current_time
        self._home_missing_since = None
        return user_data

    def should_fetch_tomorrow_data(
        self,
        current_price_info: list[dict[str, Any]] | None,
    ) -> bool:
        """
        Determine if tomorrow's data should be requested from the API.

        This is the key intelligence that prevents API spam:
        - Tibber publishes tomorrow's prices around 13:00 each day
        - Before 13:00, requesting tomorrow data will always fail → wasted API call
        - If we already have tomorrow data, no need to request it again

        The decision logic:
        1. Before 13:00 local time → Don't fetch (data not available yet)
        2. After 13:00 AND tomorrow complete → Don't fetch (already have it)
        3. After 13:00 AND tomorrow missing or incomplete → Fetch (data should be available)

        Args:
            current_price_info: List of price intervals from current coordinator data.
                               Used to check if tomorrow data already exists.

        Returns:
            True if tomorrow data should be requested, False otherwise.

        """
        # Time-travel views look at days that are fully published already, so the
        # 13:00 throttling would only stall them for the shifted morning hours.
        if self._historical:
            return True

        now = self.time.now()
        now_local = self.time.as_local(now)
        current_hour = now_local.hour

        # Before TOMORROW_DATA_CHECK_HOUR - tomorrow data not available yet
        if current_hour < TOMORROW_DATA_CHECK_HOUR:
            self._log.debug("Before %d:00 - not requesting tomorrow data", TOMORROW_DATA_CHECK_HOUR)
            return False

        # After TOMORROW_DATA_CHECK_HOUR - check if we already have tomorrow data
        if current_price_info:
            status = helpers.get_tomorrow_status({"priceInfo": current_price_info}, time=self.time)
            if status == "full":
                self._log.debug("After %d:00 but already have tomorrow data - not requesting", TOMORROW_DATA_CHECK_HOUR)
                return False
            self._log.debug("After %d:00 and tomorrow data %s - will request", TOMORROW_DATA_CHECK_HOUR, status)
            return True

        # No current data - request tomorrow data if after TOMORROW_DATA_CHECK_HOUR
        self._log.debug("After %d:00 with no current data - will request tomorrow data", TOMORROW_DATA_CHECK_HOUR)
        return True

    async def store_cache(self, last_midnight_check: datetime | None = None) -> None:
        """Store cache data (user metadata only, price data is in IntervalPool)."""
        cache_data = cache.TibberPricesCacheData(
            user_data=self._cached_user_data,
            last_user_update=self._last_user_update,
            last_midnight_check=last_midnight_check,
        )
        await cache.save_cache(self._store, cache_data, self._log)

    def _validate_user_data(self, user_data: dict, home_id: str) -> bool:
        """
        Validate user data completeness.

        Rejects incomplete/invalid data from API to prevent caching temporary errors.
        Currency information is critical - if missing, we cannot safely calculate prices.
        Exception: before a subscription starts and after it ended, Tibber sends no
        current price, so there is no currency to demand (see _get_currency_for_home).

        Args:
            user_data: User data dict from API.
            home_id: Home ID to validate against.

        Returns:
            True if data is valid and complete, False otherwise.

        """
        # After the end of a contract the API may answer without a subscription at all,
        # and before the start a contract just confirmed may have no price yet; both are
        # expected then and not worth a warning every time.
        level = logging.DEBUG if self.subscription_phase in (PHASE_PENDING, PHASE_ENDED) else logging.WARNING

        if not user_data:
            self._log.log(level, "User data validation failed: Empty data")
            return False

        viewer = user_data.get("viewer")
        if not viewer or not isinstance(viewer, dict):
            self._log.log(level, "User data validation failed: Missing or invalid viewer")
            return False

        homes = viewer.get("homes")
        if not homes or not isinstance(homes, list) or len(homes) == 0:
            self._log.log(level, "User data validation failed: No homes found")
            return False

        # Find our home and validate it has required data
        home_found = False
        for home in homes:
            if home.get("id") == home_id:
                home_found = True

                # Validate home has timezone (required for cursor calculation)
                if not home.get("timeZone"):
                    self._log.log(level, "User data validation failed: Home missing timezone")
                    return False

                # Currency is REQUIRED - we cannot function without it
                # The currency is nested in currentSubscription.priceInfo.current.currency
                subscription = home.get("currentSubscription")
                if not subscription:
                    self._log.log(
                        level,
                        "User data validation failed: Home has no active subscription",
                    )
                    return False

                # Not started yet / already ended: no current price exists, and nothing is fetched anyway
                if self._has_no_price_yet(subscription):
                    break

                price_info = subscription.get("priceInfo")
                if not price_info:
                    self._log.log(
                        level,
                        "User data validation failed: Home subscription has no priceInfo",
                    )
                    return False

                current = price_info.get("current")
                if not current:
                    self._log.log(
                        level,
                        "User data validation failed: Home priceInfo has no current data",
                    )
                    return False

                currency = current.get("currency")
                if not currency:
                    self._log.log(
                        level,
                        "User data validation failed: Home has no currency",
                    )
                    return False

                break

        if not home_found:
            self._log.log(level, "User data validation failed: Home not found in homes list")
            return False

        self._log.debug("User data validation passed")
        return True

    async def update_user_data_if_needed(self, current_time: datetime) -> bool:
        """
        Update user data if needed (daily check).

        Only accepts complete and valid data. If API returns incomplete data
        (e.g., during maintenance), keeps existing cached data and retries later.

        Once the subscription ended, the cached data is final: Tibber stops sending
        a current subscription, and what the entities show is cached anyway. The
        daily check then only looks for a renewed contract, and anything that is
        not one is dropped without a warning.

        While the subscription is pending, the check runs hourly: once Tibber confirms
        the switch the status turns "running", often weeks before the start, and the
        prices come with it. A copy that cannot be used yet is tried again an hour later.

        An account without this home is only accepted once the home was missing for
        HOME_MISSING_GRACE. The home then counts as removed, and is looked for hourly.

        Returns:
            True if user data was updated, False otherwise

        Raises:
            TibberPricesApiClientAuthenticationError: If Tibber rejected the token.

        """
        phase = self.subscription_phase
        if phase == PHASE_ENDED:
            # The clock of the entities stands still on the last day of the contract, the daily check goes on
            current_time = dt_util.now()
        if self.home_missing:
            interval = MISSING_HOME_UPDATE_INTERVAL
        elif phase == PHASE_PENDING:
            interval = PENDING_USER_UPDATE_INTERVAL
        else:
            interval = self._user_update_interval
        if self._last_user_update is None or as_utc(current_time) - as_utc(self._last_user_update) >= interval:
            ended = phase == PHASE_ENDED
            try:
                self._log.debug("Updating user data")
                user_data = await self.api.async_get_viewer_details()

                # Validate before caching
                valid = self._validate_user_data(user_data, self.home_id)
                if valid:
                    self._home_missing_since = None
                elif self._home_counts_as_removed(user_data, current_time):
                    self._cached_user_data = user_data
                    self._last_user_update = current_time
                    return True
                if ended and (not valid or self._phase_of(find_subscription(user_data, self.home_id)) == PHASE_ENDED):
                    # Nothing new to learn: look again tomorrow, not every 15 minutes
                    self._last_user_update = current_time
                    return False
                if not valid and phase == PHASE_PENDING:
                    # E.g. "running" before Tibber's first price: keep the pending copy, look again in an hour
                    self._log.debug("User data not usable yet - keeping the pending copy")
                    self._last_user_update = current_time
                    return False
                if not valid:
                    self._log.warning(
                        "Rejecting incomplete user data from API - keeping existing cached data",
                    )
                    return False  # Keep existing data, don't update timestamp

                # Data is valid, cache it
                self._cached_user_data = user_data
                self._last_user_update = current_time
                self._log.debug("User data updated successfully")
            except TibberPricesApiClientTransientError as ex:
                self._log.log(_failure_level(ex), "Failed to update user data: %s", ex)
                return False  # Update failed
            else:
                return True  # User data was updated
        return False  # No update needed

    async def _ensure_user_data(self, current_time: datetime) -> bool:
        """
        Make sure user data is cached before anything depends on it.

        User data carries the home's timezone, which the price cursor needs, and the
        subscription, which decides whether prices are fetched at all.

        Returns:
            True if user data was fetched, False if the cached copy was usable.

        Raises:
            TibberPricesApiClientAuthenticationError: If Tibber rejected the token, cached copy or not.
            TibberPricesApiClientError: If user data cannot be fetched or is incomplete.

        """
        # Cached data that no longer passes validation is stale in a way the daily
        # refresh would not fix in time: e.g. the contract started since, and the
        # copy from before has no current price to take the currency from.
        if self._cached_user_data and self._validate_user_data(self._cached_user_data, self.home_id):
            return False

        self._log.info("User data not cached or outdated, fetching before price data")
        try:
            user_data = await self.api.async_get_viewer_details()
        except TibberPricesApiClientTransientError as ex:
            return self._keep_cached_user_data(ex)

        # Validate data before accepting it (especially on initial setup)
        if not self._validate_user_data(user_data, self.home_id):
            return self._keep_cached_user_data(TibberPricesApiClientError("Received incomplete user data from API"))

        self._cached_user_data = user_data
        self._last_user_update = current_time
        return True

    def _keep_cached_user_data(self, ex: Exception) -> bool:
        """
        Fall back to the cached user data after a failed refresh.

        Returns:
            False, when a cached copy exists to keep using.

        Raises:
            TibberPricesApiClientRateLimitError: If Tibber rate-limited the request and there is no cached copy.
            TibberPricesApiClientUnreachableError: If Tibber did not answer and there is no cached copy.
            TibberPricesApiClientError: If there is no cached copy to fall back to.

        """
        if self._cached_user_data:
            # An outdated copy still beats failing every cycle; the next update tries again
            self._log.log(_failure_level(ex), "Could not refresh outdated user data, keeping the cached copy: %s", ex)
            return False
        if isinstance(ex, (TibberPricesApiClientRateLimitError, TibberPricesApiClientUnreachableError)):
            # The coordinator reads the type: retry_after for a rate limit, the log level for an unreachable Tibber.
            raise ex
        msg = f"Failed to fetch user data (required for price fetching): {ex}"
        raise TibberPricesApiClientError(msg) from ex

    async def fetch_home_data(
        self,
        home_id: str,
        current_time: datetime,
        *,
        include_tomorrow: bool = True,
    ) -> tuple[dict[str, Any], bool]:
        """
        Fetch data for a single home via pool.

        Args:
            home_id: Home ID to fetch data for.
            current_time: Current time for timestamp in result.
            include_tomorrow: If True, request tomorrow's data too. If False,
                             only request up to end of today.

        Returns:
            Tuple of (data_dict, api_called):
            - data_dict: Dictionary with timestamp, home_id, price_info, currency.
            - api_called: True if API was called to fetch missing data.

        """
        if not home_id:
            self._log.warning("No home ID provided - cannot fetch price data")
            return (
                {
                    "timestamp": current_time,
                    "home_id": "",
                    "price_info": [],
                    "currency": "EUR",
                },
                False,  # No API call made
            )

        # Ensure we have user_data before fetching price data
        # This is critical for timezone-aware cursor calculation
        await self._ensure_user_data(current_time)

        # At this point, _cached_user_data is guaranteed to be not None (checked above)
        if not self._cached_user_data:
            msg = "User data unexpectedly None after fetch attempt"
            raise TibberPricesApiClientError(msg)

        # Retrieve price data via IntervalPool (single source of truth).
        # Tibber has no prices for a contract that has not started, and none to add once
        # it ended: the former needs no request, the latter only what is already cached.
        phase = self.subscription_phase
        if phase == PHASE_PENDING:
            self._log.debug("Subscription has not started yet - not fetching price data")
            price_info, api_called = [], False
        elif phase == PHASE_ENDED:
            self._log.debug("Subscription has ended - serving cached price data only")
            price_info = self._interval_pool.get_cached_sensor_data()
            api_called = False
        else:
            price_info, api_called = await self._fetch_via_pool(include_tomorrow=include_tomorrow)

        # Extract currency for this home from user_data
        currency = self._get_currency_for_home(home_id)

        self._log.debug(
            "Successfully fetched data (%d intervals, api_called=%s)",
            len(price_info),
            api_called,
        )

        return (
            {
                "timestamp": current_time,
                "home_id": home_id,
                "price_info": price_info,
                "currency": currency,
            },
            api_called,
        )

    async def _fetch_via_pool(
        self,
        *,
        include_tomorrow: bool = True,
    ) -> tuple[list[dict[str, Any]], bool]:
        """
        Retrieve price data via IntervalPool.

        The IntervalPool is the single source of truth for price data:
        - Handles actual API calls to Tibber
        - Manages deduplication and caching
        - Provides intervals from day-before-yesterday to end-of-today/tomorrow

        This method delegates to the Pool's get_sensor_data() which returns
        all relevant intervals for sensor display.

        Args:
            include_tomorrow: If True, request tomorrow's data too. If False,
                             only request up to end of today. This prevents
                             API spam before 13:00 when Tibber doesn't have
                             tomorrow data yet.

        Returns:
            Tuple of (intervals, api_called):
            - intervals: List of price interval dicts.
            - api_called: True if API was called to fetch missing data.

        """
        # user_data is guaranteed by fetch_home_data(), but needed for type narrowing
        if self._cached_user_data is None:
            return [], False  # No data, no API call

        self._log.debug(
            "Retrieving price data via interval pool (include_tomorrow=%s)",
            include_tomorrow,
        )
        intervals, api_called = await self._interval_pool.get_sensor_data(include_tomorrow=include_tomorrow)

        return intervals, api_called

    def _get_currency_for_home(self, home_id: str) -> str:
        """
        Get currency for a specific home from cached user_data.

        Note: The cached user_data is validated before storage, so if we have
        cached data it should contain valid currency. This method extracts
        the currency from the nested structure.

        Returns:
            Currency code (e.g., "EUR", "NOK", "SEK").

        Raises:
            TibberPricesApiClientError: If currency cannot be determined.

        """
        if not self._cached_user_data:
            msg = "No user data cached - cannot determine currency"
            self._log.error(msg)
            raise TibberPricesApiClientError(msg)

        viewer = self._cached_user_data.get("viewer", {})
        homes = viewer.get("homes", [])

        for home in homes:
            if home.get("id") == home_id:
                # Extract currency from nested structure
                # Use 'or {}' to handle None values (homes without active subscription)
                subscription = home.get("currentSubscription") or {}
                price_info = subscription.get("priceInfo") or {}
                current = price_info.get("current") or {}
                currency = current.get("currency")

                if not currency and self._has_no_price_yet(subscription):
                    # No current price before the contract starts or after it ended:
                    # the currency of the home's country is what Tibber bills in there.
                    currency = get_default_currency_for_home(home)
                    self._log.debug("No current price yet or any more - using %s from the home's country", currency)

                if not currency:
                    # This should not happen if validation worked correctly
                    msg = f"Home {partial_redact(home_id)} has no active subscription - currency unavailable"
                    self._log.error(msg)
                    raise TibberPricesApiClientError(msg)

                self._log.debug("Extracted currency %s", currency)
                return currency

        # Home not found in cached data - data validation should have caught this
        msg = f"Home {partial_redact(home_id)} not found in user data - data validation failed"
        self._log.error(msg)
        raise TibberPricesApiClientError(msg)

    def _home_counts_as_removed(self, user_data: dict[str, Any], current_time: datetime) -> bool:
        """
        Note whether an answer of Tibber lacks this home, and return True once it was missing for long enough.

        An answer without a list of homes is incomplete and says nothing about the home.
        """
        homes = (user_data.get("viewer") or {}).get("homes")
        if not isinstance(homes, list):
            return False
        if any(home.get("id") == self.home_id for home in homes):
            self._home_missing_since = None
            return False
        if self._home_missing_since is None:
            self._home_missing_since = current_time
        return as_utc(current_time) - as_utc(self._home_missing_since) >= HOME_MISSING_GRACE

    def _check_home_exists(self, home_id: str) -> bool:
        """
        Check if a home ID exists in cached user data.

        Args:
            home_id: The home ID to check.

        Returns:
            True if home exists, False otherwise.

        """
        if not self._cached_user_data:
            # No user data yet - assume home exists (will be checked on next update)
            return True

        viewer = self._cached_user_data.get("viewer", {})
        homes = viewer.get("homes", [])

        return any(home.get("id") == home_id for home in homes)

    async def handle_main_entry_update(
        self,
        current_time: datetime,
        home_id: str,
        transform_fn: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        current_price_info: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """
        Handle update for main entry - fetch data for this home.

        The IntervalPool is the single source of truth for price data:
        - It handles API fetching, deduplication, and caching internally
        - We decide WHEN to fetch tomorrow data (after 13:00, if not already present)
        - This prevents API spam before 13:00 when Tibber doesn't have tomorrow data

        This method:
        1. Updates user data if needed (daily)
        2. Determines if tomorrow data should be requested
        3. Fetches price data via IntervalPool
        4. Transforms result for coordinator

        Args:
            current_time: Current time for update decisions.
            home_id: Home ID to fetch data for.
            transform_fn: Function to transform raw data for coordinator.
            current_price_info: Current price intervals (from coordinator.data["priceInfo"]).
                               Used to check if tomorrow data already exists.

        Returns:
            Tuple of (transformed_data, api_called):
            - transformed_data: Transformed data dict for coordinator.
            - api_called: True if API was called to fetch missing data.

        """
        # Update user data if needed (daily check)
        user_data_updated = await self.update_user_data_if_needed(current_time)

        # Check if this home still exists in user data after update
        # This detects when a home was removed from the Tibber account
        home_exists = self._check_home_exists(home_id)
        if not home_exists:
            self._log.warning("Home not found in Tibber account")
            if user_data_updated:
                await self.store_cache()
            # Return a special marker in the result that coordinator can check
            result = transform_fn({})
            result["_home_not_found"] = True  # Special marker for coordinator
            return result, False  # No API call made (home doesn't exist)

        # Stale or missing user data (e.g. the contract started since) is replaced before it is used
        user_data_updated = await self._ensure_user_data(current_time) or user_data_updated

        # Determine if we should request tomorrow data
        include_tomorrow = self.should_fetch_tomorrow_data(current_price_info)

        # Fetch price data via IntervalPool
        self._log.debug(
            "Fetching price data via interval pool (include_tomorrow=%s)",
            include_tomorrow,
        )
        raw_data, api_called = await self.fetch_home_data(home_id, current_time, include_tomorrow=include_tomorrow)

        # Parse timestamps immediately after fetch
        raw_data = helpers.parse_all_timestamps(raw_data, time=self.time)

        # Store user data cache (price data persisted by IntervalPool)
        if user_data_updated:
            await self.store_cache()

        # Transform for main entry
        return transform_fn(raw_data), api_called

    async def handle_api_error(
        self,
        error: Exception,
    ) -> None:
        """
        Handle API errors - re-raise appropriate exceptions.

        Note: With IntervalPool as source of truth, there's no local price cache
        to fall back to. The Pool has its own persistence, so on next update
        it will use its cached intervals if API is unavailable.
        """
        if isinstance(error, TibberPricesApiClientAuthenticationError):
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="invalid_access_token",
            ) from error

        failure = UpdateFailedUnreachable if isinstance(error, TibberPricesApiClientUnreachableError) else UpdateFailed
        raise failure(
            translation_domain=DOMAIN,
            translation_key="api_request_failed",
            translation_placeholders={"error": str(error)},
            retry_after=bounded_retry_after(error),
        ) from error

    @property
    def cached_user_data(self) -> dict[str, Any] | None:
        """Get cached user data."""
        return self._cached_user_data

    @property
    def last_user_update(self) -> datetime | None:
        """Return when user data was last fetched or restored."""
        return self._last_user_update
