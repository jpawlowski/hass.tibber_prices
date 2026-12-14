"""
The keys whose values never leave Home Assistant unredacted: in diagnostics and in the API response log.

Both end up attached to public issues. Entry titles are built from the home's address (see user_flow
`_get_entry_title`), so they go too, as do the home id and anything that identifies a person, a place or a
credential. Matching is by key name at any depth.
"""

from typing import Any, Final

REDACTED: Final = "**REDACTED**"

REDACT_KEYS: Final = frozenset(
    {
        "access_token",
        "address",
        "address1",
        "address2",
        "address3",
        "api_token",
        "appAvatar",
        "appNickname",
        "city",
        "consumptionEan",
        "email",
        "firstName",
        "gridAreaCode",
        "gridCompany",
        "homeId",
        "home_id",
        "id",
        "lastName",
        "latitude",
        "login",
        "longitude",
        "mobile",
        "name",
        "password",
        "postalCode",
        "productionEan",
        "title",
        "token",
        "userId",
    }
)


def redact_data(data: Any) -> Any:
    """Return a copy with the values of REDACT_KEYS replaced, as Home Assistant's `async_redact_data` does."""
    if isinstance(data, list):
        return [redact_data(item) for item in data]
    if not isinstance(data, dict):
        return data
    return {
        key: REDACTED if key in REDACT_KEYS and value is not None and value != "" else redact_data(value)
        for key, value in data.items()
    }


def partial_redact(value: object) -> str:
    """Keep the first and last four characters of an ID, or nothing of a short one."""
    if not isinstance(value, str) or len(value) < 16:
        return REDACTED
    return f"{value[:4]}***{value[-4:]}"
