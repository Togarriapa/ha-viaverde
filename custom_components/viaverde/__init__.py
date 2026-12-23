"""Via Verde customer-area data in Home Assistant."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

import aiohttp

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import LISBON, ApiError, AuthError, ViaVerdeClient
from .const import DOMAIN
from .stats import build_points, fetch_from, last_day

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]

type ViaVerdeConfigEntry = ConfigEntry[DataUpdateCoordinator[dict]]


def statistic_id(entry: ConfigEntry) -> str:
    return f"{DOMAIN}:spend_{entry.entry_id.lower()}"


async def _import_statistics(hass: HomeAssistant, entry: ConfigEntry, client: ViaVerdeClient) -> None:
    """Add the daily spend of complete days since the last stored point (12 months at first)."""
    stat_id = statistic_id(entry)
    last = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, stat_id, True, {"sum"}
    )
    row = (last.get(stat_id) or [None])[0]
    stored_day = last_day(row["start"]) if row else None
    base = float(row.get("sum") or 0.0) if row else 0.0
    today = datetime.now(LISBON).date()
    start = fetch_from(stored_day, today)
    if start is None:
        return
    points = build_points(await client.fetch_daily(start), base, today, stored_day)
    if not points:
        return
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE, has_sum=True, name="Via Verde spend", source=DOMAIN,
            statistic_id=stat_id, unit_class=None, unit_of_measurement="EUR",
        ),
        [StatisticData(start=p["start"], state=p["state"], sum=p["sum"]) for p in points],
    )


async def async_setup_entry(hass: HomeAssistant, entry: ViaVerdeConfigEntry) -> bool:
    # Own session with its own cookie jar: the login lives in a cookie. Closed on unload.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
    entry.async_on_unload(session.close)
    client = ViaVerdeClient(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    if entry.title != entry.data[CONF_USERNAME]:
        hass.config_entries.async_update_entry(entry, title=entry.data[CONF_USERNAME])

    async def update() -> dict:
        try:
            summary = await client.fetch_summary()
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:
            raise UpdateFailed(str(err)) from err
        try:
            await _import_statistics(hass, entry, client)
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Exception:  # noqa: BLE001 - statistics are a bonus, never break the sensors
            _LOGGER.warning("Could not import the Via Verde statistics", exc_info=True)
        return summary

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
