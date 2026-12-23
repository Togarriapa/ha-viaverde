"""Via Verde sensors: spend (total, per service, per plate), last movement, statement, balance."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ViaVerdeConfigEntry
from .api import slug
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
    ViaVerdeSensorDescription(
        key="credit_balance",
        translation_key="credit_balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d: d.get("balance"),  # None (unknown) when the page can't be read
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ViaVerdeConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(ViaVerdeSensor(entry, desc) for desc in SENSORS)
    known: set[tuple[str, str]] = set()

    @callback
    def add_new() -> None:
        """Create a sensor for each service type / plate seen for the first time."""
        new = []
        for kind, group in (("service", "by_service"), ("plate", "by_plate")):
            for name in coordinator.data.get(group) or {}:
                if (kind, name) not in known:
                    known.add((kind, name))
                    new.append(ViaVerdeGroupSensor(entry, kind, name))
        if new:
            async_add_entities(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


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



class ViaVerdeGroupSensor(CoordinatorEntity, SensorEntity):
    """This month's spend for one service type (Autoestradas...) or one licence plate."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, entry: ViaVerdeConfigEntry, kind: str, name: str) -> None:
        super().__init__(entry.runtime_data)
        self._group = f"by_{kind}"
        self._name = name
        self._attr_translation_key = f"{kind}_spend"
        self._attr_translation_placeholders = {kind: name}
        self._attr_unique_id = f"{entry.unique_id}_{kind}_{slug(name)}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name="Via Verde",
            manufacturer="Via Verde",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def _group_data(self) -> dict[str, Any]:
        return self.coordinator.data[self._group].get(self._name) or {}

    @property
    def native_value(self) -> float:
        return self._group_data.get("total", 0.0)  # nothing yet this month

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self._group_data
        attrs: dict[str, Any] = {"movements": d.get("count", 0)}
        if "last" in d:
            attrs.update({f"last_{k}": v for k, v in d["last"].items()})
        return attrs
