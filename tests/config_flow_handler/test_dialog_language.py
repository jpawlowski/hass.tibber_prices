"""The texts a dialog puts together follow whoever sees it, not the language of Home Assistant."""

from collections.abc import Iterator
from typing import Any

from aiohttp.test_utils import make_mocked_request
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser

from custom_components.tibber_prices.config_flow_handler import TibberPricesConfigFlowHandler
from custom_components.tibber_prices.const import DOMAIN
from homeassistant.components.frontend.storage import async_user_store
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.http import current_request

# Home Assistant keeps the user of a request under a plain string
pytestmark = [pytest.mark.integration, pytest.mark.filterwarnings("ignore::aiohttp.web_exceptions.NotAppKeyWarning")]


@pytest.fixture
def browser(hass: HomeAssistant, request: pytest.FixtureRequest) -> Iterator[MockUser]:
    """Send everything from a browser with these languages, as a signed-in user."""
    user = MockUser().add_to_hass(hass)
    sent = make_mocked_request("POST", "/", headers={"Accept-Language": getattr(request, "param", "en-US,de-DE;q=0.9")})
    sent["hass_user"] = user
    token = current_request.set(sent)
    yield user
    current_request.reset(token)


async def _choose_in_profile(hass: HomeAssistant, user: MockUser, language: str) -> None:
    await (await async_user_store(hass, user.id)).async_set_item("language", {"language": language})


async def _chart_export_status(hass: HomeAssistant) -> str:
    entry = MockConfigEntry(domain=DOMAIN, minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION)
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "chart_data_export"})
    return result["description_placeholders"]["sensor_status_info"]


@pytest.mark.parametrize(
    ("browser", "expected"),
    [
        pytest.param("de-DE,en;q=0.5", "Sensor ist deaktiviert", id="german"),
        pytest.param("no", "Sensoren er deaktivert", id="norwegian"),
        pytest.param("fr-FR,de;q=0.5", "Sensor is disabled", id="not-translated"),
        pytest.param("*", "sensorn är avaktiverad", id="any"),
        pytest.param("", "sensorn är avaktiverad", id="none"),
    ],
    indirect=["browser"],
)
@pytest.mark.usefixtures("browser")
async def test_without_a_choice_in_the_profile_the_browser_decides(hass: HomeAssistant, expected: str) -> None:
    """Home Assistant's own language, Swedish here, counts only where the browser names none."""
    hass.config.language = "sv"
    assert expected in await _chart_export_status(hass)


async def test_the_profile_wins_over_the_browser(hass: HomeAssistant, browser: MockUser) -> None:
    """The choice in the profile is the language the rest of the dialog has."""
    await _choose_in_profile(hass, browser, "de")
    assert "Sensor ist deaktiviert" in await _chart_export_status(hass)


@pytest.mark.parametrize(
    ("subscription", "expected"),
    [
        pytest.param(None, "⚠️ (Kein aktiver Vertrag)", id="none"),
        pytest.param(
            {"status": "ended", "validFrom": "2020-01-01T00:00:00+01:00", "validTo": "2021-01-01T00:00:00+01:00"},
            "⚠️ (Vertrag abgelaufen)",
            id="ended",
        ),
        pytest.param(
            {"status": "pending", "validFrom": "2099-01-01T00:00:00+01:00", "validTo": None},
            "⚠️ (Vertrag beginnt bald)",
            id="pending",
        ),
    ],
)
@pytest.mark.usefixtures("mock_api")
async def test_the_note_about_a_contract_is_translated(
    hass: HomeAssistant,
    browser: MockUser,
    tibber_viewer: dict[str, Any],
    subscription: dict[str, Any] | None,
    expected: str,
) -> None:
    """Each home without a running contract says so in the language of the profile."""
    await _choose_in_profile(hass, browser, "de")
    tibber_viewer["homes"][0]["currentSubscription"] = subscription
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flow.async_configure(result["flow_id"], {CONF_ACCESS_TOKEN: "token"})
    [field] = result["data_schema"].schema.values()
    assert field.config["options"][0]["label"].endswith(expected)


async def test_the_choice_of_another_account_is_translated(
    hass: HomeAssistant, browser: MockUser, config_entry: MockConfigEntry
) -> None:
    """Also before anything else has loaded this language."""
    await _choose_in_profile(hass, browser, "nl")
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    [field] = result["data_schema"].schema.values()
    assert field.config["options"][-1]["label"] == "Nieuw Tibber account API-token toevoegen"


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        pytest.param(1, " wird durch eine Konfigurations-Entität gesteuert**", id="one"),
        pytest.param(2, "**2 Felder werden durch Konfigurations-Entitäten gesteuert**", id="two"),
    ],
)
async def test_the_warnings_of_a_step_are_translated(
    hass: HomeAssistant, browser: MockUser, count: int, expected: str
) -> None:
    """Sensors are named as Home Assistant names them in that language."""
    await _choose_in_profile(hass, browser, "de")
    entry = MockConfigEntry(domain=DOMAIN, minor_version=TibberPricesConfigFlowHandler.MINOR_VERSION)
    entry.add_to_hass(hass)
    for key in ("best_price_flex_override", "best_price_min_distance_override")[:count]:
        er.async_get(hass).async_get_or_create("number", DOMAIN, f"{entry.entry_id}_{key}", config_entry=entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "best_price"})

    texts = result["description_placeholders"]
    assert expected in texts["override_warning"]
    assert "Derzeit ist kein Sensor aktiviert" in texts["entity_warning"]
    assert "*Bestpreis" in texts["entity_warning"]
    assert "best_price" not in texts["entity_warning"]
