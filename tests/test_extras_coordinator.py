"""Extras coordinator: making failed indicator fetches visible in the log."""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant

from custom_components.smartmannheim_klima.api import SmartMannheimError
from custom_components.smartmannheim_klima.coordinator import ExtrasCoordinator

NO_DATA = {
    "timeSeriesId": "9e2255d8-b4dd-4fdf-a87f-e63fd1041adb",
    "indicator": None,
    "timestamp": "2026-12-06T07:50:27.000Z",
    "warning": {"code": "NO_DATA_FOUND", "data": {"name": ""}},
    "displayName": "UBA - Mannheim Friedrichsring, Feinstaub PM₂,₅",
}
VALUE = {**NO_DATA, "indicator": 15, "warning": None}


def _coordinator(hass: HomeAssistant, get_aqi) -> ExtrasCoordinator:
    client = MagicMock()
    client.get_aqi_indicator = AsyncMock(side_effect=get_aqi)
    return ExtrasCoordinator(
        hass, client, include_pollen=False, include_aqi=True, include_dwd=False
    )


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


async def test_no_data_found_warns_once(hass: HomeAssistant, caplog) -> None:
    """A valid HTTP 200 carrying no indicator must not fail silently."""
    coordinator = _coordinator(hass, [NO_DATA] * 8)
    caplog.set_level(logging.INFO)

    await coordinator._async_update_data()
    first = _warnings(caplog)
    # One warning per affected series, naming the station, the metric and the cause.
    assert len(first) == 4
    assert any("AQI friedrichsring/pm25" in m and "NO_DATA_FOUND" in m for m in first)

    # A second poll of the same outage stays quiet.
    await coordinator._async_update_data()
    assert _warnings(caplog) == first


async def test_recovery_is_logged(hass: HomeAssistant, caplog) -> None:
    coordinator = _coordinator(hass, [NO_DATA] * 4 + [VALUE] * 4)
    caplog.set_level(logging.INFO)

    await coordinator._async_update_data()
    data = await coordinator._async_update_data()

    assert data["aqi"]["friedrichsring"]["pm25"]["indicator"] == 15
    assert any("delivering data again" in r.getMessage() for r in caplog.records)


async def test_fetch_error_warns_once(hass: HomeAssistant, caplog) -> None:
    coordinator = _coordinator(hass, SmartMannheimError("HTTP 503 for …"))
    caplog.set_level(logging.INFO)

    await coordinator._async_update_data()
    warnings = _warnings(caplog)
    assert len(warnings) == 4
    assert all("HTTP 503" in m for m in warnings)

    await coordinator._async_update_data()
    assert _warnings(caplog) == warnings


async def test_no_data_reading_is_passed_through(hass: HomeAssistant) -> None:
    """The reading itself is kept, so sensors keep their existing behaviour."""
    coordinator = _coordinator(hass, [NO_DATA] * 4)
    data = await coordinator._async_update_data()
    assert data["aqi"]["friedrichsring"]["pm25"]["warning"]["code"] == "NO_DATA_FOUND"
