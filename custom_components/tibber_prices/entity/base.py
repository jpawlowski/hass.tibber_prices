"""TibberPricesEntity class."""

from functools import cached_property
from typing import TYPE_CHECKING, Any

from custom_components.tibber_prices.const import get_attribution
from custom_components.tibber_prices.coordinator import TibberPricesDataUpdateCoordinator
from custom_components.tibber_prices.entity_utils.device import build_device_info, entity_unique_id
from custom_components.tibber_prices.utils.attribute_specs import declared_keys, excluded_keys, report_undeclared
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.config_entries import ConfigSubentry
    from homeassistant.helpers.entity import EntityDescription


class TibberPricesEntity(CoordinatorEntity[TibberPricesDataUpdateCoordinator]):
    """TibberPricesEntity class."""

    _attr_has_entity_name = True
    entity_description: EntityDescription

    def __init__(
        self,
        coordinator: TibberPricesDataUpdateCoordinator,
        subentry: ConfigSubentry | None = None,
        *,
        entity_description: EntityDescription | None = None,
    ) -> None:
        """
        Initialize.

        Args:
            coordinator: Coordinator feeding this entity.
            subentry: Time-travel subentry this entity belongs to, if any. It
                gets its own device; the platform must additionally pass
                `config_subentry_id` to async_add_entities so Home Assistant
                files that device under the subentry.
            entity_description: Description of this entity. When given, the
                unique ID is built from its key, on `_unique_id_base()`.

        """
        super().__init__(coordinator)

        self.subentry = subentry

        if entity_description is not None:
            self.entity_description = entity_description
            self._attr_unique_id = entity_unique_id(self._unique_id_base(), entity_description.key, subentry)

        self._attr_attribution = get_attribution(coordinator.hass.config.language or "en")

        # Device info is shared across all platforms - see entity_utils/device.py
        self._attr_device_info = build_device_info(coordinator, subentry)

    def _unique_id_base(self) -> str:
        """Return the prefix of this entity's unique ID: the config entry ID."""
        return self.coordinator.config_entry.entry_id

    @cached_property
    def _declared_attribute_keys(self) -> frozenset[str]:
        """Return the attribute keys this entity's description declares (worked out once)."""
        return declared_keys(self.entity_description)

    def _apply_recorder_exclusions(self, *extra: str) -> None:
        """
        Leave the attributes out of the recorder that this entity's description doesn't keep.

        Every declared attribute is excluded unless it is declared `history=True`, so what the
        recorder stores is decided per entity, where the attribute is declared. Home Assistant sets
        `_state_info` for each entity (`async_internal_added_to_hass`, before `async_added_to_hass`)
        and reads it on every state write; this adds to the set it started with. A class-level
        `_unrecorded_attributes` would apply to every entity of the class alike.
        """
        info = self._state_info
        self._state_info = {
            **info,
            "unrecorded_attributes": info["unrecorded_attributes"]
            | excluded_keys(self.entity_description)
            | set(extra),
        }

    def _screen_attributes(self, attributes: Mapping[str, Any]) -> None:
        """
        Check what the entity exposes against its declaration.

        An attribute without a declaration is reported (see `report_undeclared`) and left out of the
        recorder from then on: what nobody decided to keep doesn't fill the database, whatever branch of
        a builder produced it.
        """
        undeclared = report_undeclared(self.entity_description, attributes, self._declared_attribute_keys)
        info = self._state_info
        if undeclared and info is not None and not undeclared <= info["unrecorded_attributes"]:
            self._state_info = {**info, "unrecorded_attributes": info["unrecorded_attributes"] | undeclared}

    @property
    def available(self) -> bool:
        """
        Return if entity is available.

        Entity is unavailable when:
        - Coordinator has not completed first update (no data yet)
        - Coordinator has encountered an error (last_update_success = False)

        Note: Auth failures are handled by coordinator's update method,
        which raises ConfigEntryAuthFailed and triggers reauth flow.
        """
        # Return False if coordinator not ready or has errors
        # Return True if coordinator has data (bool conversion handles None/empty)
        return self.coordinator.last_update_success and bool(self.coordinator.data)
