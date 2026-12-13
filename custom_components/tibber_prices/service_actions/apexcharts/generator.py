"""The data_generator code of a series: a get_chartdata call from the browser."""

from dataclasses import dataclass
import json
from typing import Any

from custom_components.tibber_prices.const import DOMAIN


@dataclass(frozen=True, slots=True)
class TibberPricesChartSource:
    """What every series of one card asks get_chartdata for."""

    entry_id: str
    view_id: str
    days: tuple[str, ...]
    """Empty: get_chartdata's rolling window (yesterday and today, or today and tomorrow)."""
    price_source: str
    subunit: bool


def chartdata_generator(
    source: TibberPricesChartSource, resolution: str, filters: dict[str, Any] | None = None, *, band: bool = False
) -> str:
    """
    Return the data_generator code that fetches one series.

    With a filter, get_chartdata cuts the series into segments with nulls between them;
    without one (all prices), it returns the plain series. `band` maps every value to 1
    for an overlay that fills the height of its 0..1 axis.
    """
    data: dict[str, Any] = {"entry_id": source.entry_id}
    if source.view_id:
        data["view_id"] = source.view_id
    if source.days:
        data["day"] = list(source.days)
    data |= {
        **(filters or {}),
        "resolution": resolution,
        "output_format": "array_of_arrays",
        "insert_nulls": "segments" if filters else "none",
        "subunit_currency": source.subunit,
        "price_source": source.price_source,
    }
    call = json.dumps(
        {
            "type": "call_service",
            "domain": DOMAIN,
            "service": "get_chartdata",
            "return_response": True,
            "service_data": data,
        },
        ensure_ascii=False,
    )
    result = (
        "response.response.data.map((point) => [point[0], point[1] === null ? null : 1])"
        if band
        else "response.response.data"
    )
    return f"const response = await hass.callWS({call});\nreturn {result};"
