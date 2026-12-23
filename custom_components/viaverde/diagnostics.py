"""Diagnostics with the account, plates and contract numbers redacted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import ViaVerdeConfigEntry

TO_REDACT = {
    "username", "password", "email", "title", "unique_id", "plate", "licence_plate", "contract",
    "document", "nif", "identifier", "identifiers", "ContractNumber", "DocumentNumber",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ViaVerdeConfigEntry
) -> dict[str, Any]:
    data = dict(entry.runtime_data.data or {})
    # Plates are the keys here, so number them instead.
    data["by_plate"] = {f"plate_{i}": v for i, v in enumerate((data.get("by_plate") or {}).values())}
    return async_redact_data(
        {
            "entry": {"title": entry.title, "unique_id": entry.unique_id, "data": dict(entry.data)},
            "data": data,
        },
        TO_REDACT,
    )
