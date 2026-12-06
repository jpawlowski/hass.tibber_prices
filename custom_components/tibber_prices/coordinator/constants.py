"""Constants for coordinator module."""

from datetime import timedelta

# Storage version for storing data
STORAGE_VERSION = 1

# Update interval for DataUpdateCoordinator timer
# This determines how often Timer #1 runs to check if updates are needed.
# Actual API calls only happen when:
# - Cache is invalid (different day, corrupted)
# - Tomorrow data missing after 13:00
# - No cached data exists
UPDATE_INTERVAL = timedelta(minutes=15)

# Lower bound for the wait after a rate limit, so "Retry-After: 0" does not poll in a loop.
RATE_LIMIT_MIN_RETRY_AFTER = 10  # seconds

# Quarter-hour boundaries for entity state updates (minutes: 00, 15, 30, 45)
QUARTER_HOUR_BOUNDARIES = (0, 15, 30, 45)

# Hour after which tomorrow's price data is expected (13:00 local time)
TOMORROW_DATA_CHECK_HOUR = 13

# Random delay range for tomorrow data checks (spread API load)
# When tomorrow data is missing after 13:00, wait 0-30 seconds before fetching
# This prevents all HA instances from requesting simultaneously
TOMORROW_DATA_RANDOM_DELAY_MAX = 30  # seconds

# Entity keys that require quarter-hour updates (time-sensitive entities)
# These entities calculate values based on current time and need updates every 15 minutes
# All other entities only update when new API data arrives
TIME_SENSITIVE_ENTITY_KEYS = frozenset(
    {
        # Current/next/previous price sensors
        "current_interval_price",
        "current_interval_price_base",
        "next_interval_price",
        "previous_interval_price",
        # Current/next/previous price levels
        "current_interval_price_level",
        "next_interval_price_level",
        "previous_interval_price_level",
        # Rolling hour calculations (5-interval windows)
        "current_hour_average_price",
        "next_hour_average_price",
        "current_hour_price_level",
        "next_hour_price_level",
        # Current/next/previous price ratings
        "current_interval_price_rating",
        "next_interval_price_rating",
        "previous_interval_price_rating",
        "current_hour_price_rating",
        "next_hour_price_rating",
        # Future average sensors (rolling N-hour windows from next interval)
        "next_avg_1h",
        "next_avg_2h",
        "next_avg_3h",
        "next_avg_4h",
        "next_avg_5h",
        "next_avg_6h",
        "next_avg_8h",
        "next_avg_12h",
        # Current/future price trend sensors (time-sensitive, update at interval boundaries)
        "current_price_trend",
        "next_price_trend_change",
        # Price trend sensors
        "price_outlook_1h",
        "price_outlook_2h",
        "price_outlook_3h",
        "price_outlook_4h",
        "price_outlook_5h",
        "price_outlook_6h",
        "price_outlook_8h",
        "price_outlook_12h",
        # Price trajectory sensors (first-half vs second-half window comparison)
        "price_trajectory_2h",
        "price_trajectory_3h",
        "price_trajectory_4h",
        "price_trajectory_5h",
        "price_trajectory_6h",
        "price_trajectory_8h",
        "price_trajectory_12h",
        # Trailing/leading 24h calculations (based on current interval)
        "trailing_price_average",
        "leading_price_average",
        "trailing_price_min",
        "trailing_price_max",
        "leading_price_min",
        "leading_price_max",
        # Binary sensors that check if current time is in a period
        "peak_price_period",
        "best_price_period",
        # Binary sensors for current intra-day price phase
        "in_rising_price_phase",
        "in_falling_price_phase",
        "in_flat_price_phase",
        # Best/Peak price timestamp sensors (periods only change at interval boundaries)
        "best_price_end_time",
        "best_price_next_start_time",
        "peak_price_end_time",
        "peak_price_next_start_time",
        # Current price phase timing sensors (phase boundaries only change at interval boundaries)
        "current_price_phase_end_time",
        "current_price_phase_duration",
        "next_rising_phase_start_time",
        "next_falling_phase_start_time",
        "next_flat_phase_start_time",
        # Current/next price phase enum sensors
        "current_price_phase",
        "next_price_phase",
        # Price rank sensors (rank of current/next/previous interval within a day scope)
        "current_interval_price_rank_today",
        "current_interval_price_rank_tomorrow",
        "current_interval_price_rank_today_tomorrow",
        "current_hour_price_rank_today",
        "current_hour_price_rank_today_tomorrow",
        "next_interval_price_rank_today",
        "next_interval_price_rank_today_tomorrow",
        "next_hour_price_rank_today",
        "next_hour_price_rank_today_tomorrow",
        "previous_interval_price_rank_today",
        "previous_interval_price_rank_today_tomorrow",
        # Lifecycle sensor needs quarter-hour precision for state transitions:
        # - 23:45: turnover_pending (last interval before midnight)
        # - 00:00: turnover complete (after midnight API update)
        # - 13:00: searching_tomorrow (when tomorrow data search begins)
        # Uses state-change filter in _handle_time_sensitive_update() to prevent recorder spam
        "data_lifecycle_status",
        # The moment a device is showing. On a time-travel view this is the only
        # way to see its clock advance, so it must track interval boundaries
        # rather than waiting for the next API poll.
        "time_travel_reference_time",
    }
)

# Entities that require minute-by-minute updates (separate from quarter-hour updates)
# These are timing sensors that track countdown/progress within best/peak price periods
# Timestamp sensors (end_time, next_start_time) only need quarter-hour updates since periods
# can only change at interval boundaries
MINUTE_UPDATE_ENTITY_KEYS = frozenset(
    {
        # Best Price countdown/progress sensors (need minute updates)
        "best_price_remaining_minutes",
        "best_price_progress",
        "best_price_next_in_minutes",
        # Peak Price countdown/progress sensors (need minute updates)
        "peak_price_remaining_minutes",
        "peak_price_progress",
        "peak_price_next_in_minutes",
        # Current price phase countdown/progress sensors (need minute updates)
        "current_price_phase_remaining_minutes",
        "current_price_phase_progress",
        # Next-phase countdown sensors (need minute updates)
        "next_rising_phase_in_minutes",
        "next_falling_phase_in_minutes",
        "next_flat_phase_in_minutes",
        # Trend change countdown sensor (needs minute updates)
        "next_price_trend_change_in",
    }
)
