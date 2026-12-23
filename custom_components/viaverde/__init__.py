"""Via Verde customer-area data in Home Assistant."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, ViaVerdeClient
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]

type ViaVerdeConfigEntry = ConfigEntry[DataUpdateCoordinator[dict]]


async def async_setup_entry(hass: HomeAssistant, entry: ViaVerdeConfigEntry) -> bool:
    # Own session: the login lives in a cookie, kept apart from HA's shared session.
    client = ViaVerdeClient(
        async_create_clientsession(hass), entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
    )

    async def update() -> dict:
        try:
            return await client.fetch_summary()
        except ApiError as err:
            # shortcut: a changed password shows as a failed update, not a re-auth prompt.
            raise UpdateFailed(str(err)) from err

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_method=update,
        update_interval=timedelta(hours=2),  # tolls show up hours after the trip anyway
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ViaVerdeConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
