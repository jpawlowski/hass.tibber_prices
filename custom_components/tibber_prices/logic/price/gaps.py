"""Gap tolerance: smoothing short runs out of rating and level blocks."""

import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)


def _build_rating_blocks(
    rated_intervals: list[tuple[int, dict[str, Any], str]],
) -> list[tuple[int, int, str, int]]:
    """
    Build list of contiguous rating blocks from rated intervals.

    Args:
        rated_intervals: List of (original_idx, interval_dict, rating) tuples

    Returns:
        List of (start_idx, end_idx, rating, length) tuples where indices
        refer to positions in rated_intervals

    """
    blocks: list[tuple[int, int, str, int]] = []
    if not rated_intervals:
        return blocks

    block_start = 0
    current_rating = rated_intervals[0][2]

    for idx in range(1, len(rated_intervals)):
        if rated_intervals[idx][2] != current_rating:
            # End current block
            blocks.append((block_start, idx - 1, current_rating, idx - block_start))
            block_start = idx
            current_rating = rated_intervals[idx][2]

    # Don't forget the last block
    blocks.append((block_start, len(rated_intervals) - 1, current_rating, len(rated_intervals) - block_start))
    return blocks


def _build_level_blocks(
    level_intervals: list[tuple[int, dict[str, Any], str]],
) -> list[tuple[int, int, str, int]]:
    """
    Build list of contiguous price level blocks from intervals.

    Args:
        level_intervals: List of (original_idx, interval_dict, level) tuples

    Returns:
        List of (start_idx, end_idx, level, length) tuples where indices
        refer to positions in level_intervals

    """
    blocks: list[tuple[int, int, str, int]] = []
    if not level_intervals:
        return blocks

    block_start = 0
    current_level = level_intervals[0][2]

    for idx in range(1, len(level_intervals)):
        if level_intervals[idx][2] != current_level:
            # End current block
            blocks.append((block_start, idx - 1, current_level, idx - block_start))
            block_start = idx
            current_level = level_intervals[idx][2]

    # Don't forget the last block
    blocks.append((block_start, len(level_intervals) - 1, current_level, len(level_intervals) - block_start))
    return blocks


def _calculate_gravitational_pull(
    blocks: list[tuple[int, int, str, int]],
    block_idx: int,
    direction: str,
    gap_tolerance: int,
) -> tuple[int, str]:
    """
    Calculate "gravitational pull" from neighboring blocks in one direction.

    This finds the first LARGE block (> gap_tolerance) in the given direction
    and returns its size and rating. Small intervening blocks are "looked through".

    This approach ensures that small isolated blocks are always pulled toward
    the dominant large block, even if there are other small blocks in between.

    Args:
        blocks: List of (start_idx, end_idx, rating, length) tuples
        block_idx: Index of the current block being evaluated
        direction: "left" or "right"
        gap_tolerance: Maximum size of blocks considered "small"

    Returns:
        Tuple of (size, rating) of the first large block found,
        or (immediate_neighbor_size, immediate_neighbor_rating) if no large block exists

    """
    probe_range = range(block_idx - 1, -1, -1) if direction == "left" else range(block_idx + 1, len(blocks))
    total_small_accumulated = 0

    for probe_idx in probe_range:
        probe_rating = blocks[probe_idx][2]
        probe_size = blocks[probe_idx][3]

        if probe_size > gap_tolerance:
            # Found a large block - return its characteristics
            # Add any accumulated small blocks of the same rating
            if total_small_accumulated > 0:
                return (probe_size + total_small_accumulated, probe_rating)
            return (probe_size, probe_rating)

        # Small block - accumulate if same rating as what we've seen
        total_small_accumulated += probe_size

    # No large block found - return the immediate neighbor's info
    neighbor_idx = block_idx - 1 if direction == "left" else block_idx + 1
    return (blocks[neighbor_idx][3], blocks[neighbor_idx][2])


def _apply_rating_gap_tolerance(
    all_intervals: list[dict[str, Any]],
    gap_tolerance: int,
) -> None:
    """
    Apply gap tolerance to smooth out isolated rating level changes.

    This is a post-processing step after hysteresis. It identifies short sequences
    of intervals (≤ gap_tolerance) and merges them into the larger neighboring block.
    The algorithm is bidirectional - it compares block sizes on both sides and
    assigns the small block to whichever neighbor is larger.

    This matches human intuition: a single "different" interval feels like it
    should belong to the larger surrounding group.

    Example with gap_tolerance=1:
        LOW LOW LOW NORMAL LOW LOW → LOW LOW LOW LOW LOW LOW
        (single NORMAL gets merged into larger LOW block)

    Example with gap_tolerance=1 (bidirectional):
        NORMAL NORMAL HIGH NORMAL HIGH HIGH HIGH → NORMAL NORMAL HIGH HIGH HIGH HIGH HIGH
        (single NORMAL at position 4 gets merged into larger HIGH block on the right)

    Args:
        all_intervals: List of price intervals with rating_level already set (modified in-place)
        gap_tolerance: Maximum number of consecutive "different" intervals to smooth out

    Note:
        - Compares block sizes on both sides and merges small blocks into larger neighbors
        - If both neighbors have equal size, prefers the LEFT neighbor (earlier in time)
        - Skips intervals without rating_level (None)
        - Intervals must be sorted chronologically for this to work correctly
        - Multiple passes may be needed as merging can create new small blocks

    """
    if gap_tolerance <= 0:
        return

    # Extract intervals with valid rating_level in chronological order
    rated_intervals: list[tuple[int, dict[str, Any], str]] = [
        (i, interval, interval["rating_level"])
        for i, interval in enumerate(all_intervals)
        if interval.get("rating_level") is not None
    ]

    if len(rated_intervals) < 3:
        return

    # Iteratively merge small blocks until no more changes
    max_iterations = 10
    total_corrections = 0

    for iteration in range(max_iterations):
        blocks = _build_rating_blocks(rated_intervals)
        corrections_this_pass = _merge_small_blocks(blocks, rated_intervals, gap_tolerance)
        total_corrections += corrections_this_pass

        if corrections_this_pass == 0:
            break

        _LOGGER.debug(
            "Gap tolerance pass %d: merged %d small blocks",
            iteration + 1,
            corrections_this_pass,
        )

    if total_corrections > 0:
        _LOGGER.debug("Gap tolerance: total %d block merges across all passes", total_corrections)


def _apply_level_gap_tolerance(
    all_intervals: list[dict[str, Any]],
    gap_tolerance: int,
) -> None:
    """
    Apply gap tolerance to smooth out isolated price level changes.

    Similar to rating gap tolerance, but operates on Tibber's "level" field
    (VERY_CHEAP, CHEAP, NORMAL, EXPENSIVE, VERY_EXPENSIVE). Identifies short
    sequences of intervals (≤ gap_tolerance) and merges them into the larger
    neighboring block.

    Example with gap_tolerance=1:
        CHEAP CHEAP CHEAP NORMAL CHEAP CHEAP → CHEAP CHEAP CHEAP CHEAP CHEAP CHEAP
        (single NORMAL gets merged into larger CHEAP block)

    Example with gap_tolerance=1 (bidirectional):
        NORMAL NORMAL EXPENSIVE NORMAL EXPENSIVE EXPENSIVE EXPENSIVE →
        NORMAL NORMAL EXPENSIVE EXPENSIVE EXPENSIVE EXPENSIVE EXPENSIVE
        (single NORMAL at position 4 gets merged into larger EXPENSIVE block on the right)

    Args:
        all_intervals: List of price intervals with level already set (modified in-place)
        gap_tolerance: Maximum number of consecutive "different" intervals to smooth out

    Note:
        - Uses same bidirectional algorithm as rating gap tolerance
        - Compares block sizes on both sides and merges small blocks into larger neighbors
        - If both neighbors have equal size, prefers the LEFT neighbor (earlier in time)
        - Skips intervals without level (None)
        - Intervals must be sorted chronologically for this to work correctly
        - Multiple passes may be needed as merging can create new small blocks

    """
    if gap_tolerance <= 0:
        return

    # Extract intervals with valid level in chronological order
    level_intervals: list[tuple[int, dict[str, Any], str]] = [
        (i, interval, interval["level"])
        for i, interval in enumerate(all_intervals)
        if interval.get("level") is not None
    ]

    if len(level_intervals) < 3:
        return

    # Iteratively merge small blocks until no more changes
    max_iterations = 10
    total_corrections = 0

    for iteration in range(max_iterations):
        blocks = _build_level_blocks(level_intervals)
        corrections_this_pass = _merge_small_level_blocks(blocks, level_intervals, gap_tolerance)
        total_corrections += corrections_this_pass

        if corrections_this_pass == 0:
            break

        _LOGGER.debug(
            "Level gap tolerance pass %d: merged %d small blocks",
            iteration + 1,
            corrections_this_pass,
        )

    if total_corrections > 0:
        _LOGGER.debug("Level gap tolerance: total %d block merges across all passes", total_corrections)


def _merge_small_blocks(
    blocks: list[tuple[int, int, str, int]],
    rated_intervals: list[tuple[int, dict[str, Any], str]],
    gap_tolerance: int,
) -> int:
    """
    Merge small blocks into their larger neighbors.

    CRITICAL: This function collects ALL merge decisions FIRST, then applies them.
    This prevents the order of processing from affecting outcomes. Without this,
    earlier blocks could be merged incorrectly because the gravitational pull
    calculation would see already-modified neighbors instead of the original state.

    The merge decision is based on the FIRST LARGE BLOCK in each direction,
    looking through any small intervening blocks. This ensures consistent
    behavior when multiple small blocks are adjacent.

    Args:
        blocks: List of (start_idx, end_idx, rating, length) tuples
        rated_intervals: List of (original_idx, interval_dict, rating) tuples (modified in-place)
        gap_tolerance: Maximum size of blocks to merge

    Returns:
        Number of blocks merged in this pass

    """
    # Phase 1: Collect all merge decisions based on ORIGINAL block state
    merge_decisions: list[tuple[int, int, str]] = []  # (start_ri_idx, end_ri_idx, target_rating)

    for block_idx, (start, end, rating, length) in enumerate(blocks):
        if length > gap_tolerance:
            continue

        # Must have neighbors on BOTH sides (not an edge block)
        if block_idx == 0 or block_idx == len(blocks) - 1:
            continue

        # Calculate gravitational pull from each direction
        left_pull, left_rating = _calculate_gravitational_pull(blocks, block_idx, "left", gap_tolerance)
        right_pull, right_rating = _calculate_gravitational_pull(blocks, block_idx, "right", gap_tolerance)

        # Determine target rating (prefer left if equal)
        target_rating = left_rating if left_pull >= right_pull else right_rating

        if rating != target_rating:
            merge_decisions.append((start, end, target_rating))

    # Phase 2: Apply all merge decisions
    for start, end, target_rating in merge_decisions:
        for ri_idx in range(start, end + 1):
            original_idx, interval, _old_rating = rated_intervals[ri_idx]
            interval["rating_level"] = target_rating
            rated_intervals[ri_idx] = (original_idx, interval, target_rating)

    return len(merge_decisions)


def _merge_small_level_blocks(
    blocks: list[tuple[int, int, str, int]],
    level_intervals: list[tuple[int, dict[str, Any], str]],
    gap_tolerance: int,
) -> int:
    """
    Merge small price level blocks into their larger neighbors.

    CRITICAL: This function collects ALL merge decisions FIRST, then applies them.
    This prevents the order of processing from affecting outcomes. Without this,
    earlier blocks could be merged incorrectly because the gravitational pull
    calculation would see already-modified neighbors instead of the original state.

    The merge decision is based on the FIRST LARGE BLOCK in each direction,
    looking through any small intervening blocks. This ensures consistent
    behavior when multiple small blocks are adjacent.

    Args:
        blocks: List of (start_idx, end_idx, level, length) tuples
        level_intervals: List of (original_idx, interval_dict, level) tuples (modified in-place)
        gap_tolerance: Maximum size of blocks to merge

    Returns:
        Number of blocks merged in this pass

    """
    # Phase 1: Collect all merge decisions based on ORIGINAL block state
    merge_decisions: list[tuple[int, int, str]] = []  # (start_li_idx, end_li_idx, target_level)

    for block_idx, (start, end, level, length) in enumerate(blocks):
        if length > gap_tolerance:
            continue

        # Must have neighbors on BOTH sides (not an edge block)
        if block_idx == 0 or block_idx == len(blocks) - 1:
            continue

        # Calculate gravitational pull from each direction
        left_pull, left_level = _calculate_gravitational_pull(blocks, block_idx, "left", gap_tolerance)
        right_pull, right_level = _calculate_gravitational_pull(blocks, block_idx, "right", gap_tolerance)

        # Determine target level (prefer left if equal)
        target_level = left_level if left_pull >= right_pull else right_level

        if level != target_level:
            merge_decisions.append((start, end, target_level))

    # Phase 2: Apply all merge decisions
    for start, end, target_level in merge_decisions:
        for li_idx in range(start, end + 1):
            original_idx, interval, _old_level = level_intervals[li_idx]
            interval["level"] = target_level
            level_intervals[li_idx] = (original_idx, interval, target_level)

    return len(merge_decisions)
