"""The API package masks like Home Assistant does, without importing it."""

import pytest

from custom_components.tibber_prices.api.redaction import REDACT_KEYS, partial_redact, redact_data
from homeassistant.helpers import redact as ha_redact


def test_redact_data_matches_home_assistant() -> None:
    """Every REDACT_KEYS value is replaced at any depth, and empty values stay as they are."""
    data = {
        "data": {
            "viewer": {
                "userId": "user",
                "name": "",
                "login": None,
                "homes": [{"id": "home", "size": 100, "address": {"city": "Oslo"}, "nested": [[{"email": "a@b"}]]}],
            }
        },
        "errors": [],
    }

    assert redact_data(data) == ha_redact.async_redact_data(data, REDACT_KEYS)
    assert data["data"]["viewer"]["userId"] == "user"


@pytest.mark.parametrize(
    "value", ["", "short", "a" * 15, "0123456789abcdef", "96a14971-525a-4420-aae9-e5aedaa129ff", None]
)
def test_partial_redact_matches_home_assistant(value: str | None) -> None:
    """A home ID in an API log line is masked as `partial_redact` elsewhere in the integration masks it."""
    assert partial_redact(value) == ha_redact.partial_redact(value)
