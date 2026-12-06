"""
The keys whose values never leave Home Assistant unredacted: in diagnostics and in the API response log.

Both end up attached to public issues. Entry titles are built from the home's address (see user_flow
`_get_entry_title`), so they go too, as do the home id and anything that identifies a person, a place or a
credential. Matching is by key name at any depth.
"""

from typing import Final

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
