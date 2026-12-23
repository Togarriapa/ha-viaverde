"""Via Verde sensors: this month's spend, the last movement and the latest statement."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ViaVerdeConfigEntry
from .const import DOMAIN


@dataclass(frozen=True, kw_only=True)
class ViaVerdeSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


SENSORS = (
    ViaVerdeSensorDescription(
        key="month_total",
        translation_key="month_total",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d: d["month_total"],
        attrs_fn=lambda d: {"month": d["month"], "movements": d["month_count"],
                            "not_paid_yet": d["month_unpaid"]},
    ),
    ViaVerdeSensorDescription(
        key="last_movement",
        translation_key="last_movement",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d: d["last_amount"],
        attrs_fn=lambda d: d["last"],
    ),
    ViaVerdeSensorDescription(
        key="last_movement_time",
        translation_key="last_movement_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d["last"].get("ended"),
    ),
    ViaVerdeSensorDescription(
        key="statement",
        translation_key="statement",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d: d["statement_amount"],
        attrs_fn=lambda d: d["statement"],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ViaVerdeConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(ViaVerdeSensor(entry, desc) for desc in SENSORS)


class ViaVerdeSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    entity_description: ViaVerdeSensorDescription

    def __init__(self, entry: ViaVerdeConfigEntry, description: ViaVerdeSensorDescription) -> None:
        super().__init__(entry.runtime_data)
        self.entity_description = description
        self._attr_unique_id = f"{entry.unique_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name="Via Verde",
            manufacturer="Via Verde",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator.data) if fn else None
