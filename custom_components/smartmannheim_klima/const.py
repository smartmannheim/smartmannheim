"""Constants for the Smart City Mannheim integration."""
from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "smartmannheim_klima"

# --- Official climate API (api.smartmannheim.de) ------------------------
# Documented at https://api.smartmannheim.de/doc — no auth, rate-limited
# (see official.py for the interval maths).
OFFICIAL_API_BASE: Final = "https://api.smartmannheim.de"
# The sensor list may be fetched only 4x/hour; cache it across flows.
SENSOR_LIST_CACHE_TTL: Final = timedelta(minutes=15)

CONF_STATIONS: Final = "stations"
CONF_QUERY: Final = "query"

# Toggles for the three "extra" data sources discovered via the dashboard SPA.
# All default to True so a fresh install gets pollen / DWD out of the box.
CONF_INCLUDE_POLLEN: Final = "include_pollen"
CONF_INCLUDE_DWD: Final = "include_dwd"

# Pollen / DWD still come from the dashboard backends, which have no
# documented limit and refresh every 10 minutes themselves.
DEFAULT_SCAN_INTERVAL: Final = timedelta(minutes=10)
# How long a pollen / DWD value is kept after the backend stops
# delivering it: bridges short gaps, but a longer outage still shows.
EXTRAS_KEEP_FOR: Final = timedelta(hours=3)
REQUEST_TIMEOUT: Final = 30

ISSUE_TOO_MANY_SENSORS: Final = "too_many_sensors"
# A selected sensor answers 404 and has no successor; suffixed with the entry id.
ISSUE_SENSOR_REMOVED: Final = "sensor_removed"
# Shown once to installs that still had the air-quality device (removed in 0.4.0).
ISSUE_AIR_QUALITY_REMOVED: Final = "air_quality_removed"


# --- Pollen forecast (DWD via Smart Mannheim) ---------------------------
# Different backend host + account, simpler POST shape (no tile / entity).
POLLEN_API_BASE: Final = "https://dashboard.mvvsmartcities.com/api"
POLLEN_ACCOUNT_ID: Final = "62f26d3370b56edf0044eaf2"
POLLEN_TOKEN: Final = "26784a43-7be8-446c-a4a5-b960025f5939"
POLLEN_DEVICE_ID: Final = "pollen_mannheim"

# (key, timeseries_id, display_name)
# `display_name` mirrors what the SPA sends — the backend keys responses on it.
POLLEN_SERIES: Final = (
    {"key": "alder",    "timeseries_id": "e35d2aa3-9fe4-4fbc-9f2e-53711c155623", "display_name": "Pollenflug Gefahrenindex (DWD), Erle"},
    {"key": "birch",    "timeseries_id": "63b2802c-6ced-47b1-a759-c03efcdd8d5f", "display_name": "Pollenflug Gefahrenindex (DWD), Birke"},
    {"key": "hazel",    "timeseries_id": "3d8af28f-5896-4305-b908-c981f2892d9b", "display_name": "Pollenflug Gefahrenindex (DWD), Hasel"},
    {"key": "ash",      "timeseries_id": "396ecf7f-cf24-4773-8952-e8eb4d1290fe", "display_name": "Pollenflug Gefahrenindex (DWD), Esche"},
    {"key": "grasses",  "timeseries_id": "d6227427-43b6-45c4-9a24-1ff501e5537c", "display_name": "Pollenflug Gefahrenindex (DWD), Graeser"},
    {"key": "rye",      "timeseries_id": "8f55eedd-f019-4fe5-9108-96f0826a18a2", "display_name": "Pollenflug Gefahrenindex (DWD), Roggen"},
    {"key": "mugwort",  "timeseries_id": "13454090-b60e-47d0-8a49-935552cb1649", "display_name": "Pollenflug Gefahrenindex (DWD), Beifuss"},
    {"key": "ragweed",  "timeseries_id": "ea8911d6-05f4-423e-b656-e7ee78385518", "display_name": "Pollenflug Gefahrenindex (DWD), Ambrosia"},
)


# --- Klimadaten DWD-Station Mannheim -----------------------------------
DWD_API_BASE: Final = "https://dashboard.mvvsmartcities.com/api"
DWD_ACCOUNT_ID: Final = "6233165a7faac33eade2c539"
DWD_TOKEN: Final = "fcea867d-8c40-4507-bb88-43ced0dbcbf5"
DWD_DEVICE_ID: Final = "dwd_station_mannheim"

# Metrics from the official DWD station 0301-001-11. Wind speed is a
# derived series (km/h): requested as "timeseries" the backend answers
# NO_DATA_FOUND, so it carries definition_type "computeddata".
DWD_SERIES: Final = (
    {"key": "temperature",   "timeseries_id": "80decc91-8945-4fea-8e47-2c40afa8a1b4", "display_name": "0301-001-11, mittl. Temperatur"},
    {"key": "humidity",      "timeseries_id": "354e7ba2-4adc-4d2e-ad61-c76e935809e1", "display_name": "0301-001-11, mittl. rel. Feuchtigkeit"},
    {"key": "wind_speed",    "timeseries_id": "5c93debd-0f12-43a7-9f9c-aa6622fb4129", "display_name": "mittl. Windgeschwindigkeit DWD", "definition_type": "computeddata"},
    {"key": "precipitation", "timeseries_id": "5c9f6eff-d6cd-4132-a9fd-0bc96c16ac28", "display_name": "0301-001-11, mittl. Niederschlag"},
    # Same series, summed by the backend from local midnight until now.
    {"key": "precipitation_today", "timeseries_id": "5c9f6eff-d6cd-4132-a9fd-0bc96c16ac28", "display_name": "0301-001-11, mittl. Niederschlag", "aggregation": "sum", "window": "today"},
)
