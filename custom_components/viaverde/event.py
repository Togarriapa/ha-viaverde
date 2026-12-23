"""Via Verde event: fires once for each new movement."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ViaVerdeConfigEntry
from .const import DOMAIN

MAX_SEEN = 500


async def async_setup_entry(
    hass: HomeAssistant, entry: ViaVerdeConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ViaVerdeMovementEvent(hass, entry)])


class ViaVerdeMovementEvent(CoordinatorEntity, EventEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "movement"
    _attr_event_types = ["new_movement"]

    def __init__(self, hass: HomeAssistant, entry: ViaVerdeConfigEntry) -> None:
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.unique_id}_movement"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name="Via Verde",
            manufacturer="Via Verde",
            entry_type=DeviceEntryType.SERVICE,
        )
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.seen")
        self._seen: dict[str, None] = {}  # ordered, oldest first
        self._last_data: dict | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        stored = await self._store.async_load()
        if stored is None:  # first run ever: what exists now is not "new"
            self._seen = dict.fromkeys(m["key"] for m in self.coordinator.data["movements"])
            self._save()
        else:  # movements made while Home Assistant was down are announced now
            self._seen = dict.fromkeys(stored.get("keys", []))
            self._announce()
        self._last_data = self.coordinator.data

    def _save(self) -> None:
        self._seen = dict.fromkeys(list(self._seen)[-MAX_SEEN:])
        self._store.async_delay_save(lambda: {"keys": list(self._seen)}, 10)

    def _announce(self) -> None:
        new = [m for m in self.coordinator.data["movements"] if m["key"] not in self._seen]
        for m in new:
            self._seen[m["key"]] = None
            attrs = {k: m[k] for k in ("amount", "date", "description", "service", "plate")
                     if m.get(k) is not None}
            self._trigger_event("new_movement", attrs)
        if new:
            self._save()

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.data is self._last_data:  # failed refresh: same data again
            return
        self._last_data = self.coordinator.data
        self._announce()
        self.async_write_ha_state()
