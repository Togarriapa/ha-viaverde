"""Via Verde binary sensor: on while this month has movements not paid yet."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ViaVerdeConfigEntry
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ViaVerdeConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ViaVerdeUnpaid(entry)])


class ViaVerdeUnpaid(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "unpaid"

    def __init__(self, entry: ViaVerdeConfigEntry) -> None:
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.unique_id}_unpaid"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name="Via Verde",
            manufacturer="Via Verde",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def is_on(self) -> bool:
        return self.coordinator.data["month_unpaid_count"] > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data
        return {"unpaid_amount": d["month_unpaid"], "unpaid_count": d["month_unpaid_count"]}
