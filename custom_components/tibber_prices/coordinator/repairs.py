"""
Repair issue management for Tibber Prices integration.

This module handles creation and cleanup of repair issues that notify users
about problems requiring attention in the Home Assistant UI.

Repair Types:
1. Tomorrow Data Missing - Warns when tomorrow's price data is unavailable after 18:00
2. Persistent Rate Limits - Warns when API rate limiting persists after multiple errors
3. Home Not Found - Warns when a home no longer exists in the Tibber account
4. API Outage - Warns when the API has been unreachable for a prolonged period (time-based)
"""

from datetime import timedelta
import logging
from typing import TYPE_CHECKING

from custom_components.tibber_prices.const import DOMAIN
from homeassistant.helpers import issue_registry as ir

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# Repair issue tracking thresholds
TOMORROW_DATA_WARNING_HOUR = 18  # Warn after 18:00 if tomorrow data missing
RATE_LIMIT_WARNING_THRESHOLD = 3  # Warn after 3 consecutive rate limit errors

# How long the integration silently cushions an API outage (serving cached data
# or hard-failing) before surfacing a repair issue. The cushioning itself is
# unbounded: as long as cached data covers the current interval, sensors keep
# working across every update cycle. This delay only governs WHEN we inform the
# user about a prolonged outage, independent of the update interval or how often
# the API was retried.
OUTAGE_REPAIR_DELAY = timedelta(hours=2)


class TibberPricesRepairManager:
    """Manage repair issues for Tibber Prices integration."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        home_name: str,
        log_prefix: str,
        *,
        enabled: bool = True,
    ) -> None:
        """
        Initialize repair manager.

        Args:
            hass: Home Assistant instance
            entry_id: Config entry ID for this home
            home_name: Display name of the home (for user-friendly messages)
            log_prefix: Prefix identifying the home in log lines, never its name
            enabled: When False every method is a no-op. Time-travel subentries
                share their parent's entry_id, so letting them manage repairs
                would mean two coordinators creating and clearing the same
                issue IDs. Their data problems are the live entry's problems -
                the live coordinator reports them.

        """
        self._hass = hass
        self._entry_id = entry_id
        self._home_name = home_name
        self._log_prefix = log_prefix
        self._enabled = enabled

        # Track consecutive rate limit errors
        self._rate_limit_error_count = 0

        # Track when an ongoing API outage started (None = no active outage).
        # Set on the first failed/degraded update, cleared on a genuine success.
        self._outage_since: datetime | None = None

    def _issue(self, key: str) -> ir.IssueEntry | None:
        """Return the stored issue; a restart leaves it inactive until it is created again."""
        return ir.async_get(self._hass).async_get_issue(DOMAIN, f"{key}_{self._entry_id}")

    def _shown(self, key: str) -> bool:
        """Return whether the issue was created since the last restart; creating it again keeps an "ignore"."""
        return (issue := self._issue(key)) is not None and issue.active

    def _stored(self, key: str) -> bool:
        """Return whether there is an issue to delete, also one an earlier run left behind."""
        return self._issue(key) is not None

    async def check_tomorrow_data_availability(
        self,
        has_tomorrow_data: bool,
        current_time: datetime,
    ) -> None:
        """
        Check if tomorrow data is available and create/clear repair as needed.

        Creates repair if:
        - Current hour >= 18:00 (after expected data availability)
        - Tomorrow's data is missing

        Clears repair if:
        - Tomorrow's data is now available

        Args:
            has_tomorrow_data: Whether tomorrow's data is available
            current_time: Current local datetime for hour check

        """
        if not self._enabled:
            return
        should_warn = current_time.hour >= TOMORROW_DATA_WARNING_HOUR and not has_tomorrow_data

        if should_warn and not self._shown("tomorrow_data_missing"):
            await self._create_tomorrow_data_repair()
        elif not should_warn and self._stored("tomorrow_data_missing"):
            await self._clear_tomorrow_data_repair()

    async def track_rate_limit_error(self) -> None:
        """
        Track rate limit error and create repair if threshold exceeded.

        Increments rate limit error counter and creates repair issue
        if threshold (3 consecutive errors) is reached.
        """
        if not self._enabled:
            return
        self._rate_limit_error_count += 1

        if self._rate_limit_error_count >= RATE_LIMIT_WARNING_THRESHOLD and not self._shown("rate_limit_exceeded"):
            await self._create_rate_limit_repair()

    async def clear_rate_limit_tracking(self) -> None:
        """
        Clear rate limit error tracking after successful API call.

        Resets counter and clears any active repair issue.
        """
        if not self._enabled:
            return
        self._rate_limit_error_count = min(self._rate_limit_error_count, 0)

        if self._stored("rate_limit_exceeded"):
            await self._clear_rate_limit_repair()

    async def track_api_failure(self, current_time: datetime) -> None:
        """
        Track an ongoing API outage and surface a repair after a prolonged period.

        Call this on every update cycle where the integration could NOT fetch fresh
        data - whether it served cached data as a fallback (degraded) or failed
        outright (no cache). The first such call records the outage start time; once
        the outage has lasted longer than ``OUTAGE_REPAIR_DELAY`` a repair issue is
        created. This is time-based (not retry/cycle-count based) so it reflects the
        real outage duration regardless of the update interval.

        Args:
            current_time: Current time of this update cycle.

        """
        if not self._enabled:
            return
        if self._outage_since is None:
            self._outage_since = current_time

        outage_duration = current_time - self._outage_since
        if outage_duration >= OUTAGE_REPAIR_DELAY and not self._shown("api_outage"):
            await self._create_outage_repair()

    async def clear_api_failure_tracking(self) -> None:
        """
        Clear outage tracking after a genuinely successful API fetch.

        Resets the outage start time and clears any active outage repair. Call this
        only when fresh data was actually received (NOT when serving cached data as
        a fallback, which still counts as an ongoing outage).
        """
        if not self._enabled:
            return
        self._outage_since = None

        if self._stored("api_outage"):
            await self._clear_outage_repair()

    async def create_home_not_found_repair(self) -> None:
        """
        Create repair for home no longer found in Tibber account.

        This indicates the home was deleted from the user's Tibber account
        but the config entry still exists in Home Assistant.
        """
        if not self._enabled:
            return
        if self._shown("home_not_found"):
            return

        _LOGGER.warning(
            "%s Home not found in Tibber account - creating repair issue",
            self._log_prefix,
        )

        ir.async_create_issue(
            self._hass,
            DOMAIN,
            f"home_not_found_{self._entry_id}",
            config_entry_id=self._entry_id,
            # Its fix (repairs.py) removes the home's entry, as the notice suggests
            is_fixable=True,
            severity=ir.IssueSeverity.ERROR,
            translation_key="home_not_found",
            translation_placeholders={
                "home_name": self._home_name,
                "entry_id": self._entry_id,
            },
            data={"entry_id": self._entry_id},
        )

    async def clear_home_not_found_repair(self) -> None:
        """Clear home not found repair (home is available again or entry removed)."""
        if not self._enabled:
            return
        if not self._stored("home_not_found"):
            return

        _LOGGER.debug("%s Clearing home not found repair", self._log_prefix)

        ir.async_delete_issue(
            self._hass,
            DOMAIN,
            f"home_not_found_{self._entry_id}",
        )

    async def _create_tomorrow_data_repair(self) -> None:
        """Create repair issue for missing tomorrow data."""
        _LOGGER.warning(
            "%s Tomorrow's price data missing after %d:00 - creating repair issue",
            self._log_prefix,
            TOMORROW_DATA_WARNING_HOUR,
        )

        ir.async_create_issue(
            self._hass,
            DOMAIN,
            f"tomorrow_data_missing_{self._entry_id}",
            config_entry_id=self._entry_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="tomorrow_data_missing",
            translation_placeholders={
                "home_name": self._home_name,
                "warning_hour": str(TOMORROW_DATA_WARNING_HOUR),
            },
        )

    async def _clear_tomorrow_data_repair(self) -> None:
        """Clear tomorrow data repair issue."""
        _LOGGER.debug("%s Tomorrow's data now available - clearing repair issue", self._log_prefix)

        ir.async_delete_issue(
            self._hass,
            DOMAIN,
            f"tomorrow_data_missing_{self._entry_id}",
        )

    async def _create_rate_limit_repair(self) -> None:
        """Create repair issue for persistent rate limiting."""
        _LOGGER.warning(
            "%s Persistent API rate limiting detected (%d consecutive errors) - creating repair issue",
            self._log_prefix,
            self._rate_limit_error_count,
        )

        ir.async_create_issue(
            self._hass,
            DOMAIN,
            f"rate_limit_exceeded_{self._entry_id}",
            config_entry_id=self._entry_id,
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="rate_limit_exceeded",
            translation_placeholders={
                "home_name": self._home_name,
                "error_count": str(self._rate_limit_error_count),
            },
        )

    async def _clear_rate_limit_repair(self) -> None:
        """Clear rate limit repair issue."""
        _LOGGER.debug("%s Rate limiting resolved - clearing repair issue", self._log_prefix)

        ir.async_delete_issue(
            self._hass,
            DOMAIN,
            f"rate_limit_exceeded_{self._entry_id}",
        )

    async def _create_outage_repair(self) -> None:
        """Create repair issue for a prolonged API outage."""
        since = self._outage_since.isoformat(timespec="minutes") if self._outage_since else "unknown"
        _LOGGER.warning(
            "%s Prolonged Tibber API outage (no fresh data since %s) - creating repair issue",
            self._log_prefix,
            since,
        )

        ir.async_create_issue(
            self._hass,
            DOMAIN,
            f"api_outage_{self._entry_id}",
            config_entry_id=self._entry_id,
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="api_outage",
            translation_placeholders={
                "home_name": self._home_name,
                "since": since,
            },
        )

    async def _clear_outage_repair(self) -> None:
        """Clear API outage repair issue."""
        _LOGGER.debug("%s Tibber API reachable again - clearing outage repair issue", self._log_prefix)

        ir.async_delete_issue(
            self._hass,
            DOMAIN,
            f"api_outage_{self._entry_id}",
        )
