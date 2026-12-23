"""Via Verde event: fires once for each new movement."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ViaVerdeConfigEntry
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ViaVerdeConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ViaVerdeMovementEvent(entry)])


class ViaVerdeMovementEvent(CoordinatorEntity, EventEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "movement"
    _attr_event_types = ["new_movement"]

    def __init__(self, entry: ViaVerdeConfigEntry) -> None:
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.unique_id}_movement"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name="Via Verde",
            manufacturer="Via Verde",
            entry_type=DeviceEntryType.SERVICE,
        )
        # shortcut: the seen set lives in memory and starts from the first refresh, so movements
        # made while HA was down are not announced; persist it if that ever matters.
        self._seen = {m["key"] for m in self.coordinator.data["movements"]}

    @callback
    def _handle_coordinator_update(self) -> None:
        for m in self.coordinator.data["movements"]:
            if m["key"] in self._seen:
                continue
            self._seen.add(m["key"])
            attrs = {k: m[k] for k in ("amount", "date", "description", "service", "plate")
                     if m.get(k) is not None}
            self._trigger_event("new_movement", attrs)
        self.async_write_ha_state()
