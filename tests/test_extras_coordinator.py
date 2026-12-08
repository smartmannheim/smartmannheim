"""Extras coordinator: failed indicator fetches are logged and bridged."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.smartmannheim_klima.api import SmartMannheimError
from custom_components.smartmannheim_klima.const import DWD_SERIES, EXTRAS_KEEP_FOR
from custom_components.smartmannheim_klima.coordinator import ExtrasCoordinator
from custom_components.smartmannheim_klima.sensor import _timestamp_attr

NO_DATA = {
    "timeSeriesId": "80decc91-8945-4fea-8e47-2c40afa8a1b4",
    "indicator": None,
    "timestamp": "2026-12-06T07:50:27.000Z",
    "warning": {"code": "NO_DATA_FOUND", "data": {"name": ""}},
    "displayName": "0301-001-11, mittl. Temperatur",
}
VALUE = {**NO_DATA, "indicator": 15, "warning": None}
# One poll fetches every DWD series once.
N = len(DWD_SERIES)


def _coordinator(hass: HomeAssistant, get_dwd) -> ExtrasCoordinator:
    client = MagicMock()
    client.get_dwd_indicator = AsyncMock(side_effect=get_dwd)
    return ExtrasCoordinator(hass, client, include_pollen=False, include_dwd=True)


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


async def test_no_data_found_warns_once(hass: HomeAssistant, caplog) -> None:
    """A valid HTTP 200 carrying no indicator must not fail silently."""
    coordinator = _coordinator(hass, [NO_DATA] * 2 * N)
    caplog.set_level(logging.INFO)

    await coordinator._async_update_data()
    first = _warnings(caplog)
    # One warning per affected series, naming the series and the cause.
    assert len(first) == N
    assert any("DWD temperature" in m and "NO_DATA_FOUND" in m for m in first)

    # A second poll of the same outage stays quiet.
    await coordinator._async_update_data()
    assert _warnings(caplog) == first


async def test_recovery_is_logged(hass: HomeAssistant, caplog) -> None:
    coordinator = _coordinator(hass, [NO_DATA] * N + [VALUE] * N)
    caplog.set_level(logging.INFO)

    await coordinator._async_update_data()
    data = await coordinator._async_update_data()

    assert data["dwd"]["temperature"]["indicator"] == 15
    assert any("delivering data again" in r.getMessage() for r in caplog.records)


async def test_fetch_error_warns_once(hass: HomeAssistant, caplog) -> None:
    coordinator = _coordinator(hass, SmartMannheimError("HTTP 503 for …"))
    caplog.set_level(logging.INFO)

    await coordinator._async_update_data()
    warnings = _warnings(caplog)
    assert len(warnings) == N
    assert all("HTTP 503" in m for m in warnings)

    await coordinator._async_update_data()
    assert _warnings(caplog) == warnings


async def test_no_data_reading_is_passed_through(hass: HomeAssistant) -> None:
    """The reading itself is kept, so sensors keep their existing behaviour."""
    coordinator = _coordinator(hass, [NO_DATA] * N)
    data = await coordinator._async_update_data()
    assert data["dwd"]["temperature"]["warning"]["code"] == "NO_DATA_FOUND"


async def _poll(coordinator: ExtrasCoordinator) -> dict:
    """One update cycle, stored like DataUpdateCoordinator does."""
    coordinator.data = await coordinator._async_update_data()
    return coordinator.data


def _temp(data: dict) -> dict | None:
    return data["dwd"]["temperature"]


async def test_last_value_is_kept_during_outage(hass: HomeAssistant, caplog) -> None:
    coordinator = _coordinator(hass, [VALUE] * N + [NO_DATA] * 2 * N)
    caplog.set_level(logging.INFO)

    await _poll(coordinator)
    kept = _temp(await _poll(coordinator))
    assert kept["indicator"] == 15
    assert kept["kept_since"]
    assert any("keeping last value" in m for m in _warnings(caplog))

    # Still kept on the next poll, with the time the outage was first seen.
    again = _temp(await _poll(coordinator))
    assert again["indicator"] == 15
    assert again["kept_since"] == kept["kept_since"]
    assert _timestamp_attr(again)["kept_since"] == kept["kept_since"]


async def test_fetch_error_keeps_last_value(hass: HomeAssistant) -> None:
    coordinator = _coordinator(hass, [VALUE] * N + [SmartMannheimError("HTTP 503")] * N)
    await _poll(coordinator)
    assert _temp(await _poll(coordinator))["indicator"] == 15


async def test_kept_value_expires(
    hass: HomeAssistant, caplog, freezer: FrozenDateTimeFactory
) -> None:
    coordinator = _coordinator(hass, [VALUE] * N + [NO_DATA] * 3 * N)
    caplog.set_level(logging.INFO)
    await _poll(coordinator)

    freezer.tick(EXTRAS_KEEP_FOR - timedelta(minutes=10))
    assert _temp(await _poll(coordinator))["indicator"] == 15

    freezer.tick(timedelta(minutes=20))
    expired = _temp(await _poll(coordinator))
    # The backend's own answer is shown again, so the entity goes unavailable.
    assert expired["indicator"] is None
    assert "kept_since" not in expired
    assert any("no longer shown" in r.getMessage() for r in caplog.records)

    # Still no value: nothing is revived.
    assert _temp(await _poll(coordinator))["indicator"] is None


async def test_recovery_drops_kept_marker(hass: HomeAssistant) -> None:
    coordinator = _coordinator(hass, [VALUE] * N + [NO_DATA] * N + [VALUE] * N)
    await _poll(coordinator)
    await _poll(coordinator)
    fresh = _temp(await _poll(coordinator))
    assert fresh["indicator"] == 15
    assert "kept_since" not in fresh


async def test_nothing_to_keep_after_start(hass: HomeAssistant, caplog) -> None:
    coordinator = _coordinator(hass, [NO_DATA] * N)
    assert _temp(await _poll(coordinator))["indicator"] is None
    assert any("no earlier value" in m for m in _warnings(caplog))


async def test_daily_sum_is_not_kept_into_the_next_day(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    tz = dt_util.get_default_time_zone()
    freezer.move_to(datetime(2026, 12, 6, 23, 30, tzinfo=tz))
    calls = {"n": 0}

    async def get_dwd(series):
        calls["n"] += 1
        if calls["n"] <= len(DWD_SERIES):
            return {"indicator": 4.2, "timestamp": "2026-12-06T22:20:00.000Z"}
        raise SmartMannheimError("HTTP 503")

    client = MagicMock()
    client.get_dwd_indicator = AsyncMock(side_effect=get_dwd)
    coordinator = ExtrasCoordinator(
        hass, client, include_pollen=False, include_dwd=True
    )
    await _poll(coordinator)

    freezer.move_to(datetime(2026, 12, 7, 0, 10, tzinfo=tz))
    data = await _poll(coordinator)
    # Yesterday's total must not show up as today's ...
    assert data["dwd"]["precipitation_today"] is None
    # ... while plain readings are still bridged.
    assert data["dwd"]["temperature"]["indicator"] == 4.2
