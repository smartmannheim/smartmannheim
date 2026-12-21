"""Smart City Mannheim integration."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import metadata
from .api import SmartMannheimClient
from .const import (
    CONF_INCLUDE_DWD,
    CONF_INCLUDE_POLLEN,
    DOMAIN,
    DWD_DEVICE_ID,
    ISSUE_AIR_QUALITY_REMOVED,
    ISSUE_TOO_MANY_SENSORS,
    POLLEN_DEVICE_ID,
)
from .coordinator import ClimateCoordinator, ExtrasCoordinator, RuntimeData
from .helpers import async_get_snapshot, get_stations, location_devices, option_flag
from .migration import async_migrate_entry  # noqa: F401  (HA looks it up here)
from .official import SENSORS_AT_MIN_INTERVAL, climate_interval_minutes
from .replacement import async_resolve_missing, remove_issue

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.DEVICE_TRACKER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry."""
    session = async_get_clientsession(hass)
    client = SmartMannheimClient(session)
    await hass.async_add_executor_job(metadata.load)
    snapshot = await async_get_snapshot(hass)

    sensors = get_stations(entry)
    climate: ClimateCoordinator | None = None
    checked: set[str] = set()
    if sensors:
        climate = ClimateCoordinator(hass, client, sensors)
        await climate.async_config_entry_first_refresh()
        sensors, checked = await _async_follow_replacements(hass, entry, client, climate)
    else:
        # Allowed: pollen / DWD still work without climate stations.
        _LOGGER.debug("No climate stations selected for %s", entry.title)

    extras: ExtrasCoordinator | None = None
    flags = {key: option_flag(entry, key) for key in (CONF_INCLUDE_POLLEN, CONF_INCLUDE_DWD)}
    if any(flags.values()):
        extras = ExtrasCoordinator(
            hass,
            client,
            include_pollen=flags[CONF_INCLUDE_POLLEN],
            include_dwd=flags[CONF_INCLUDE_DWD],
        )
        await extras.async_config_entry_first_refresh()

    runtime = RuntimeData(
        climate=climate,
        extras=extras,
        sensors=sensors,
        devices=location_devices(sensors, snapshot),
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    _update_rate_limit_issue(hass, len(sensors))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Only after the platforms re-attached migrated entities to their new
    # devices; removing a device also removes the entities still on it.
    _remove_stale_devices(hass, entry, runtime, flags)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    if climate is not None:
        _watch_missing(hass, entry, client, climate, checked)
    return True


async def _async_follow_replacements(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: SmartMannheimClient,
    climate: ClimateCoordinator,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Switch to successors of swapped sensors before entities exist.

    Runs before the update listener is registered, so changing the entry
    here does not reload it. Returns the selection and the missing sensor
    ids that were replaced or reported.
    """
    missing = set(climate.missing)
    if not missing:
        remove_issue(hass, entry)
        return climate.sensors, set()
    result = await async_resolve_missing(hass, entry, client, climate.sensors, missing)
    if result is None:
        return climate.sensors, set()
    if result.replacements:
        await climate.async_swap_sensors(result.sensors, result.replacements)
    return climate.sensors, result.settled


def _watch_missing(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: SmartMannheimClient,
    climate: ClimateCoordinator,
    checked: set[str],
) -> None:
    """Check sensors that start answering 404 while running.

    A replacement updates the entry, and its update listener reloads it.
    A missing sensor is settled once replaced or reported; until then
    (sensor list unreachable, or still listed despite the 404) it is
    checked again on later updates. The list is cached for 15 minutes.
    """
    running = False

    async def _resolve(missing: set[str]) -> None:
        nonlocal running
        try:
            result = await async_resolve_missing(hass, entry, client, climate.sensors, missing)
        finally:
            running = False
        if result is not None:
            checked.update(result.settled)

    @callback
    def _on_update() -> None:
        nonlocal running
        if running or not climate.missing - checked:
            return
        running = True
        entry.async_create_background_task(
            hass, _resolve(set(climate.missing)), f"{DOMAIN} replaced sensors"
        )

    entry.async_on_unload(climate.async_add_listener(_on_update))


def _update_rate_limit_issue(hass: HomeAssistant, sensor_count: int) -> None:
    """Tell the user when the API limit stretches the update interval."""
    if sensor_count > SENSORS_AT_MIN_INTERVAL:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_TOO_MANY_SENSORS,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_TOO_MANY_SENSORS,
            translation_placeholders={
                "count": str(sensor_count),
                "interval": str(climate_interval_minutes(sensor_count)),
                "max_sensors": str(SENSORS_AT_MIN_INTERVAL),
            },
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_TOO_MANY_SENSORS)


def _remove_stale_devices(
    hass: HomeAssistant,
    entry: ConfigEntry,
    runtime: RuntimeData,
    flags: dict[str, bool],
) -> None:
    """Drop devices of deselected stations and disabled extras.

    Removing a device also removes its entities from the entity registry,
    so nothing lingers as "no longer provided".
    """
    wanted = set(runtime.devices)
    if flags[CONF_INCLUDE_POLLEN]:
        wanted.add(POLLEN_DEVICE_ID)
    if flags[CONF_INCLUDE_DWD]:
        wanted.add(DWD_DEVICE_ID)

    dev_reg = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
        if ids and not ids & wanted:
            dev_reg.async_remove_device(device.id)
            if any(ident.startswith("aqi_") for ident in ids):
                _report_air_quality_removed(hass)


def _report_air_quality_removed(hass: HomeAssistant) -> None:
    """Explain once why the air-quality device disappeared (0.4.0).

    The device is only found on the first start after the update, so the
    notice is persistent: it stays until the user dismisses it.
    """
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_AIR_QUALITY_REMOVED,
        is_fixable=False,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_AIR_QUALITY_REMOVED,
        learn_more_url="https://github.com/smartmannheim/smartmannheim/issues/10",
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up our repair notices when the integration is removed."""
    ir.async_delete_issue(hass, DOMAIN, ISSUE_TOO_MANY_SENSORS)
    ir.async_delete_issue(hass, DOMAIN, ISSUE_AIR_QUALITY_REMOVED)
    remove_issue(hass, entry)


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload when station selection or extras toggles change in options."""
    await hass.config_entries.async_reload(entry.entry_id)
