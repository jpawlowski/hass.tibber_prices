"""
The `[[[ ]]]` code of the card.

ApexCharts Card runs it again whenever an entity it reads through `states[...]` changes, so
reading an entity is also how a piece of code subscribes to it.
"""

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .series import TibberPricesLevelSeries


def _js(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def tooltip(
    price_index: int,
    levels: Sequence[tuple[int, TibberPricesLevelSeries]],
    periods: Sequence[tuple[int, str]],
) -> str:
    """
    Return the tooltip: the price, and under it its level and the period it falls in.

    The card hands the tooltip the nearest point of every series, even one at another time,
    so a level counts only with a point at the price's own time. The period overlays have a
    start and an end point per period, so a period counts when the time lies between them.
    """
    level_list = _js([[index, level.name, level.color] for index, level in levels])
    period_list = _js([[index, name] for index, name in periods])
    return f"""[[[
  const price = rows.find((row) => row.seriesIndex === {price_index});
  if (!price) return undefined;
  const x = price.point[0];
  const X = (p) => (Array.isArray(p) ? p[0] : p.x);
  const Y = (p) => (Array.isArray(p) ? p[1] : p.y);
  const lines = [];
  const level = {level_list}.find(([i]) => points.some((p) => p.seriesIndex === i && p.point[0] === x && p.value != null));
  if (level) lines.push(`<span style="color: ${{level[2]}}">●</span> ${{level[1]}}`);
  for (const [i, name] of {period_list}) {{
    const data = w.config.series[i]?.data ?? [];
    if (data.some((p, k) => k + 1 < data.length && Y(p) != null && Y(data[k + 1]) != null && x >= X(p) && x < X(data[k + 1]))) lines.push(name);
  }}
  const sub = lines.map((line) => `<div class="tooltip-sub">${{line}}</div>`).join('');
  return `<div class="apexcharts-tooltip-title">${{title}}</div>` + rows.map((row) => row.html + (row === price ? sub : '')).join('');
]]]"""


def midnight(clock_entity: str, tomorrow_entity: str | None = None) -> str:
    """
    Return the time of the next midnight, recalculated when `clock_entity` changes.

    With `tomorrow_entity`, the midnight inside the two-day window: the next one once
    tomorrow's prices are in, else the last.
    """
    next_day = f"states[{_js(tomorrow_entity)}].state === 'on'" if tomorrow_entity else "true"
    return (
        f"[[[ states[{_js(clock_entity)}]; const day = new Date(); day.setHours(0, 0, 0, 0); "
        f"if ({next_day}) day.setDate(day.getDate() + 1); return day.getTime(); ]]]"
    )


def rolling_offset(tomorrow_entity: str) -> str:
    """Return the span offset of a two-day window: today and tomorrow once tomorrow's prices are in."""
    return f"[[[ return states[{_js(tomorrow_entity)}].state === 'on' ? '+1d' : '+0d'; ]]]"


def tomorrow_missing(tomorrow_entity: str) -> str:
    """Return a range selector `skip` that passes over tomorrow while its prices are not in."""
    return f"[[[ return start > new Date() && states[{_js(tomorrow_entity)}].state !== 'on'; ]]]"


def outlook_span(tomorrow_entity: str, clock_entity: str) -> str:
    """
    Return the graph_span of the outlook: two hours back, then up to the last price there is.

    It ends at midnight, or the midnight after once tomorrow's prices are in, and shrinks in
    whole quarter hours as each one ends (`clock_entity` changes every quarter hour). The
    span starts 120 minutes before now.
    """
    return f"""[[[
  states[{_js(clock_entity)}];
  const now = new Date();
  const quarterEnd = new Date(now);
  quarterEnd.setMinutes(Math.ceil(now.getMinutes() / 15) * 15, 0, 0);
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  const ahead = Math.ceil((midnight - quarterEnd) / 900000) * 15;
  return `${{120 + ahead + (states[{_js(tomorrow_entity)}].state === 'on' ? 1440 : 0)}}min`;
]]]"""


def metadata_bound(metadata_entity: str, attribute: str) -> str:
    """Return an axis bound from the Chart Metadata sensor; while it has none, the card's automatic one."""
    return f"[[[ return states[{_js(metadata_entity)}]?.attributes.{attribute} ?? value; ]]]"
