"""Coordinators: official climate sensors + dashboard extras."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SensorNotFoundError, SmartMannheimClient, SmartMannheimError
from .const import (
    AQI_STATIONS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    DWD_SERIES,
    EXTRAS_KEEP_FOR,
    POLLEN_SERIES,
)
from .official import climate_interval_minutes, latest_values

_LOGGER = logging.getLogger(__name__)

# Be a good citizen towards the shared backends: never fan out unboundedly.
_MAX_CONCURRENCY = 4


class ClimateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Latest values of every selected official climate sensor.

    Data shape: ``{sensorId: {param: {"value", "timestamp"}} | None}``.

    Every update costs one request per sensor, so the interval stretches
    with the number of sensors to stay within 30 requests/hour.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: SmartMannheimClient,
        sensors: list[dict[str, Any]],
    ) -> None:
        self.interval_minutes = climate_interval_minutes(len(sensors))
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_climate",
            update_interval=timedelta(minutes=self.interval_minutes),
        )
        self.client = client
        self.sensors = sensors
        self._failing: set[str] = set()

    @property
    def max_age(self) -> timedelta:
        """How long a kept value may be shown before it counts as stale."""
        return timedelta(minutes=max(60, 3 * self.interval_minutes))

    async def _async_update_data(self) -> dict[str, Any]:
        sem = asyncio.Semaphore(_MAX_CONCURRENCY)
        previous: dict[str, Any] = self.data or {}

        async def fetch(sensor: dict[str, Any]) -> tuple[str, Any]:
            sensor_id = sensor["sensorId"]
            async with sem:
                try:
                    rows = await self.client.get_measurements(sensor_id)
                except SensorNotFoundError:
                    self._log_failure(sensor, "no longer exists in the official API (HTTP 404)")
                    return sensor_id, None
                except SmartMannheimError as err:
                    return sensor_id, self._keep(sensor, previous, str(err))
            values = latest_values(rows)
            if not values:
                return sensor_id, self._keep(
                    sensor, previous, "no measurements in the last 60 minutes"
                )
            self._log_recovery(sensor)
            return sensor_id, values

        results = dict(await asyncio.gather(*(fetch(s) for s in self.sensors)))
        if self.sensors and not any(results.values()) and self._failing:
            # Nothing fetched and nothing to keep (e.g. the first refresh).
            raise UpdateFailed("No climate sensor could be fetched")
        return results

    def _keep(
        self, sensor: dict[str, Any], previous: dict[str, Any], reason: str
    ) -> dict[str, Any] | None:
        """Reuse the last good values of a sensor after a failed fetch.

        One failed request would otherwise blank the sensor for a whole
        (rate-limited) interval. Entities stop showing kept values once
        they exceed `max_age` (see KlimaSensor.available).
        """
        kept = previous.get(sensor["sensorId"])
        self._log_failure(
            sensor, f"{reason}; " + ("keeping last values" if kept else "no earlier values")
        )
        return kept

    def _log_failure(self, sensor: dict[str, Any], reason: str) -> None:
        # One warning per outage, not one per update.
        if sensor["sensorId"] not in self._failing:
            self._failing.add(sensor["sensorId"])
            _LOGGER.warning(
                "Climate sensor %s (%s): %s", sensor.get("name"), sensor["sensorId"], reason
            )

    def _log_recovery(self, sensor: dict[str, Any]) -> None:
        if sensor["sensorId"] in self._failing:
            self._failing.discard(sensor["sensorId"])
            _LOGGER.info("Climate sensor %s (%s) is delivering data again",
                         sensor.get("name"), sensor["sensorId"])


class ExtrasCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Pollen / AQI / DWD-station indicators from the dashboard backends.

    Data shape::

        {
            "pollen":   { pollen_key: {...indicator...} | None },
            "aqi":      { station_key: { meas_key: {...} | None } },
            "dwd":      { meas_key: {...} | None },
        }

    Sub-trees are only populated when their corresponding toggle is on.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: SmartMannheimClient,
        *,
        include_pollen: bool = True,
        include_aqi: bool = True,
        include_dwd: bool = True,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_extras",
            update_interval=DEFAULT_SCAN_INTERVAL,
        )
        self.client = client
        self.include_pollen = include_pollen
        self.include_aqi = include_aqi
        self.include_dwd = include_dwd
        self._failing: set[str] = set()
        # When each series last delivered a value (UTC), to expire kept ones.
        self._good_at: dict[str, datetime] = {}

    def _log_failure(self, what: str, reason: str) -> None:
        """Warn once per outage of one series, not once per update."""
        if what not in self._failing:
            self._failing.add(what)
            _LOGGER.warning("%s is not delivering data: %s", what, reason)

    def _log_recovery(self, what: str) -> None:
        if what in self._failing:
            self._failing.discard(what)
            _LOGGER.info("%s is delivering data again", what)

    def _check(
        self,
        what: str,
        data: dict[str, Any] | None,
        previous: dict[str, Any] | None,
        error: SmartMannheimError | None = None,
        *,
        today_only: bool = False,
    ) -> dict[str, Any] | None:
        """Pick the reading to publish for one series and log transitions.

        A backend answer of ``indicator: null`` plus ``warning.code`` is a
        valid HTTP 200, so it never raises and would otherwise turn the
        entity ``unavailable`` without a trace in the log. Without a value,
        the last good reading is kept for up to `EXTRAS_KEEP_FOR`.
        """
        now = dt_util.utcnow()
        if error is None and data is not None and data.get("indicator") is not None:
            self._good_at[what] = now
            self._log_recovery(what)
            return data
        if error is not None:
            reason = str(error)
        elif data is None:
            reason = "empty response"
        else:
            reason = (data.get("warning") or {}).get("code") or "no indicator in response"
        kept = self._keep(what, previous, now, today_only)
        self._log_failure(
            what, f"{reason}; " + ("keeping last value" if kept else "no earlier value")
        )
        if kept is None and previous is not None and previous.get("kept_since"):
            _LOGGER.info(
                "%s: last value is older than %s and no longer shown", what, EXTRAS_KEEP_FOR
            )
        return kept if kept is not None else data

    def _keep(
        self,
        what: str,
        previous: dict[str, Any] | None,
        now: datetime,
        today_only: bool,
    ) -> dict[str, Any] | None:
        """The previous reading, marked as kept, if it may still be shown."""
        if previous is None or previous.get("indicator") is None:
            return None
        good_at = self._good_at.get(what)
        if good_at is None or now - good_at > EXTRAS_KEEP_FOR:
            return None
        if today_only and dt_util.as_local(good_at).date() != dt_util.as_local(now).date():
            # A daily sum must not carry over into the next day.
            return None
        return {**previous, "kept_since": previous.get("kept_since") or now.isoformat()}

    async def _async_update_data(self) -> dict[str, Any]:
        sem = asyncio.Semaphore(_MAX_CONCURRENCY)
        previous: dict[str, Any] = self.data or {}

        async def guarded(coro):
            async with sem:
                return await coro

        async def fetch_pollen(
            series: dict[str, Any],
        ) -> tuple[str, dict[str, Any] | None]:
            what = f"Pollen {series['key']}"
            last = (previous.get("pollen") or {}).get(series["key"])
            try:
                data = await self.client.get_pollen_indicator(series)
            except SmartMannheimError as err:
                return series["key"], self._check(what, None, last, err)
            return series["key"], self._check(what, data, last)

        async def fetch_aqi(
            station: dict[str, Any], meas: dict[str, Any]
        ) -> tuple[str, str, dict[str, Any] | None]:
            what = f"AQI {station['key']}/{meas['key']}"
            last = ((previous.get("aqi") or {}).get(station["key"]) or {}).get(meas["key"])
            try:
                data = await self.client.get_aqi_indicator(station["entity_id"], meas)
            except SmartMannheimError as err:
                return station["key"], meas["key"], self._check(what, None, last, err)
            return station["key"], meas["key"], self._check(what, data, last)

        async def fetch_dwd(
            series: dict[str, Any],
        ) -> tuple[str, dict[str, Any] | None]:
            what = f"DWD {series['key']}"
            last = (previous.get("dwd") or {}).get(series["key"])
            today_only = series.get("window") == "today"
            try:
                data = await self.client.get_dwd_indicator(series)
            except SmartMannheimError as err:
                return series["key"], self._check(
                    what, None, last, err, today_only=today_only
                )
            return series["key"], self._check(what, data, last, today_only=today_only)

        pollen_tasks = (
            [guarded(fetch_pollen(s)) for s in POLLEN_SERIES]
            if self.include_pollen else []
        )
        aqi_tasks = (
            [
                guarded(fetch_aqi(st, m))
                for st in AQI_STATIONS
                for m in st["measurements"]
            ]
            if self.include_aqi else []
        )
        dwd_tasks = (
            [guarded(fetch_dwd(s)) for s in DWD_SERIES]
            if self.include_dwd else []
        )

        try:
            pollen_results, aqi_results, dwd_results = await asyncio.gather(
                asyncio.gather(*pollen_tasks),
                asyncio.gather(*aqi_tasks),
                asyncio.gather(*dwd_tasks),
            )
        except SmartMannheimError as err:
            raise UpdateFailed(str(err)) from err

        pollen_out: dict[str, Any] = {key: data for key, data in pollen_results}

        aqi_out: dict[str, dict[str, Any]] = {
            s["key"]: {} for s in AQI_STATIONS
        }
        for station_key, meas_key, data in aqi_results:
            aqi_out[station_key][meas_key] = data

        dwd_out: dict[str, Any] = {key: data for key, data in dwd_results}

        return {
            "pollen": pollen_out,
            "aqi": aqi_out,
            "dwd": dwd_out,
        }


@dataclass
class RuntimeData:
    """Everything the platforms need for one config entry."""

    climate: ClimateCoordinator | None
    extras: ExtrasCoordinator | None
    sensors: list[dict[str, Any]] = field(default_factory=list)
    # location key → shared device for all selected sensors at that spot
    devices: dict[str, DeviceInfo] = field(default_factory=dict)
