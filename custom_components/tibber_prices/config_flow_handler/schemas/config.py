"""Schemas for the setup, reauth and home selection steps."""

import probatio

from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)


def get_user_schema(access_token: str | None = None) -> probatio.Schema:
    """Return schema for user step (API token input)."""
    return probatio.Schema(
        {
            probatio.Required(
                CONF_ACCESS_TOKEN,
                default=access_token if access_token is not None else probatio.UNDEFINED,
            ): TextSelector(
                TextSelectorConfig(
                    type=TextSelectorType.TEXT,
                ),
            ),
        }
    )


def get_reauth_confirm_schema() -> probatio.Schema:
    """Return schema for reauth confirmation step."""
    return probatio.Schema(
        {
            probatio.Required(CONF_ACCESS_TOKEN): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT),
            ),
        }
    )


def get_select_home_schema(home_options: list[SelectOptionDict]) -> probatio.Schema:
    """Return schema for home selection step."""
    return probatio.Schema(
        {
            probatio.Required("home_id"): SelectSelector(
                SelectSelectorConfig(
                    options=home_options,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        }
    )
