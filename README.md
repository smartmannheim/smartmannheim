# Smart City Mannheim

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)

A Home Assistant integration for the public [Smart City Mannheim](https://smartmannheim.de/) data platform — climate stations, pollen forecast and the official DWD weather station, all directly in your smart home.

> **Note:** This is an independent, community-maintained project. It is not affiliated with, endorsed by or supported by Smart City Mannheim GmbH, the City of Mannheim or MVV. For questions about the data or the API itself, please contact the operators via [smartmannheim.de](https://smartmannheim.de/).

---

## What's inside

- **Climate measurement network** — via the [official Smart City Mannheim API](https://api.smartmannheim.de/doc). Pick any of the ~830 climate and wind sensors at ~440 locations: temperature, humidity, air pressure, dew point, irradiance, wind speed, gusts and direction. Sensors at the same location share one HA device with a GPS pin on the map.
- **Pollenflug (DWD)** — 8 pollen species (alder, birch, hazel, ash, grasses, rye, mugwort, ragweed) with the official DWD danger index.
- **Klimadaten DWD-Station Mannheim** — the official German Weather Service station: Temperature, Humidity, Wind speed, Precipitation.
- **Catalog-aware** — bundled snapshot of the 211-station metadata catalog enriches devices with altitude (m NN), Local Climate Zone, commissioning date and per-sensor measurement heights (where the sensor is in the catalog).

Both extra data sources (Pollen, DWD-Station) are **enabled by default** on a fresh install and can be toggled per-entry under *Configure → Zusätzliche Datenquellen*.

> **⚠️ Rate limit:** the official climate API allows **30 requests per hour**, and every selected sensor needs one request per update. Up to **5 sensors** update every 10 minutes; more sensors stretch the interval (see [Update interval](#update-interval)). A station with temperature *and* wind counts as **2 sensors**. Pollen and the DWD station are not affected.

---

## Installation

### Via HACS (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=smartmannheim&repository=smartmannheim&category=integration)

1. Open **HACS** and search for *Smart City Mannheim*
2. Open the integration and click **Download**
3. Restart Home Assistant

> Added the repository as a custom repository before? Nothing to do: HACS now treats it as a default repository and keeps updating it.

### Manually

1. Download this repository as a ZIP
2. Copy `custom_components/smartmannheim_klima` to your HA `config/custom_components/`
3. Restart Home Assistant

---

## Setup

[![Open your Home Assistant instance and start setting up Smart City Mannheim.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=smartmannheim_klima)

1. **Settings → Integrations → Add Integration → Smart City Mannheim**
2. Choose **Nach Sensorcode oder Straße suchen** and enter a sensor code or street (e.g. `0101-001`, `T-050`, `Dammstraße`) — or choose **Alle Sensoren anzeigen** to skip the search
3. Select sensor(s). The list is sorted by distance from your home, and each entry shows code, type (*Klima* / *Wind*), street (if known) and distance, e.g. `0101-001-21 · Klima · 2,3 km`. Climate and wind sensors of one station are listed next to each other; pick both to get all values of that station.
4. Add more sensors or finish. Every step shows how often your selection will update.

That's it — pollen and the DWD-Station turn on automatically.

### Changing the selection later

**Configure** on the integration tile shows a small menu:

| Option | What it does |
|---|---|
| *Sensoren suchen* / *Alle Sensoren anzeigen* | Search/select climate sensors exactly like first setup |
| *Zusätzliche Datenquellen* | Toggle Pollenflug and DWD-Station on/off |

Deselected sensors and disabled data sources are removed together with their devices and entities. You can also deselect every sensor and keep only the extra data sources.

### Air quality removed in 0.4.0

Up to 0.3.6 the integration also offered the air-quality station Mannheim Friedrichsring (LQI, PM₁₀, PM₂,₅, NO₂). The Smart City Mannheim platform stopped providing these values in December 2026 and does not plan to resume ([#10](https://github.com/smartmannheim/smartmannheim/issues/10)), so 0.4.0 removes them. On the first start after the update the air-quality device and its entities are deleted, and a notice under **Settings → Repairs** explains why; remove the old entities from your automations and dashboards. Pollen, the DWD station and your climate sensors are not affected.

The same station (`DEBW098`, id `299`) is still published by the Umweltbundesamt: see its [air data page](https://www.umweltbundesamt.de/daten/luft/luftdaten) and the API at `https://luftdaten.umweltbundesamt.de/api/air-data/v3/` (components `1` PM₁₀, `5` NO₂, `9` PM₂,₅).

To get these values back in Home Assistant, you can use the third-party integration [ha-Umweltbundesamt](https://github.com/dn5qMDW3/ha-Umweltbundesamt) (custom HACS repository). It creates one device per UBA station with PM₁₀, PM₂,₅, NO₂, O₃, SO₂, CO and an AQI sensor, and you can pick Mannheim Friedrichsring as its station. It is not part of this project and we have not tested it; report problems there.

### Upgrading from 0.2.x

0.3.0 moves the climate stations from the dashboard backend to the official API. Existing installs are **migrated automatically** on the first start:

- every old station is mapped to its official sensors (by the sensor codes in the dashboard name, else by position) — 418 of the 419 dashboard stations map;
- only the roles you actually had entities for are carried over (a station without a wind entity doesn't start costing a wind request);
- entity IDs stay the same, so **history, dashboards and automations keep working**; only the internal unique IDs change;
- the mapping ships with the integration, so migration also works while the API is unreachable.

A notification summarises the result and your new update interval. Stations that couldn't be matched are listed there and removed. Back up your `config/.storage` folder before upgrading if you want to be able to roll back.

---

## Entities

### Per selected climate sensor

Entities are created from the parameters the API lists for the sensor type. Sensors at the same position (typically one climate + one wind sensor) share one device, named after the street (if known) or the sensor codes; the codes are shown as the device's serial number.

| Entity | Unit | Sensor type | Enabled by default |
|---|---|---|---|
| Temperatur | °C | Klima | ✅ |
| Luftfeuchtigkeit | % | Klima | ✅ |
| Luftdruck | hPa | Klima | ✅ |
| Globalstrahlung, Globalstrahlung (Maximum) | W/m² | Klima | — |
| Taupunkt, Temperatur (Minimum/Maximum) | °C | Klima | — |
| Windgeschwindigkeit | m/s | Wind | ✅ |
| Windrichtung | ° | Wind | ✅ |
| Windgeschwindigkeit (Minimum), Windböe (1 s / 3 s) | m/s | Wind | — |
| Böenrichtung | ° | Wind | — |
| Station location | GPS | — | ✅ (one `device_tracker` per location) |

Disabled entities can be enabled in the device page; they cost no extra requests (one request returns all values of a sensor). The API's `minIrradiation` (implausible values) and `precipitationTick` (time of a rain event, only used with an attached MeteoRain gauge, which no Mannheim sensor has) are not exposed.

Wind speeds are reported in m/s (they match the old dashboard values 1:1, and the city sensors' readings fit the DWD station's mast measurement). Home Assistant shows them in your unit system's default (km/h for metric) unless you change the entity's display unit.

Each sensor carries these attributes (catalog fields only when the sensor code is in the catalog):

```
sensor_id:              0004A30B00F72EED
sensor_name:            0101-001-21
update_interval_min:    10
measured_at:            2026-05-28T13:50:00+02:00
measurement_height_m:   3
sensor_type_accuracy:   2/1
catalog_id:             T-016
station_id:             001
code_string:            0101-001-21
altitude_m:             96
commissioned_at:        2022-04-01
local_climate_zone:     02/01
station_type_code:      10
station_quality_code:   2
latitude / longitude:   (geo)
```

The device card itself uses the catalog data too — model becomes e.g. `Klimamessstation (Höhe 96 m NN)` and the commissioning date appears as the hardware version.

### Pollenflug Mannheim (single device)

8 sensors, one per species — Erle, Birke, Hasel, Esche, Gräser, Roggen, Beifuß, Ambrosia. State is the DWD danger index (0 / 0–1 / 1 / 1–2 / 2 / 2–3 / 3), exposed as a number (range values become their midpoint, e.g. `"1-2"` → `1.5`). Attributes:

- `level` — German label (`keine`, `gering`, `mittel`, `hoch`…)
- `level_raw` — the original value as returned by the API (so ranges aren't lost)

### DWD-Station Mannheim (single device)

| Entity | Unit | Device class |
|---|---|---|
| Temperatur | °C | `temperature` |
| Luftfeuchtigkeit | % | `humidity` |
| Windgeschwindigkeit | km/h | `wind_speed` |
| Niederschlag | mm | `precipitation` (latest 10-minute value) |
| Niederschlag heute | mm | `precipitation`, total since midnight, resets every night |

*Niederschlag heute* is summed by the backend from 00:00 (Mannheim time) until now, so Home Assistant's statistics also show daily and monthly totals. DWD data arrives about 45 minutes late, so rain shortly before midnight may only show up in the next day's total; right after midnight the value is 0 until the first data arrives.

---

## Requirements

- Home Assistant ≥ 2024.4.0
- Internet connection (`api.smartmannheim.de` for climate sensors; `dashboard.mvvsmartcities.com` for pollen and the DWD station)
- No credentials — all sources are publicly readable

---

## Update interval

**Climate sensors** follow the official API's limit of **30 requests per hour** (6 per sensor). Every update fetches each selected sensor once, so the interval is `max(10, 2 × sensors)` minutes:

| Selected sensors | Update interval |
|---|---|
| 1–5 | every 10 minutes |
| 6 | every 12 minutes |
| 8 | every 16 minutes |
| 10 | every 20 minutes |
| 15 | every 30 minutes |
| 20 | every 40 minutes |

The config and options flows show the interval for your current selection, each climate sensor exposes it as the `update_interval_min` attribute, and with more than 5 sensors a notice under **Settings → Repairs** explains the longer interval. The sensor list itself (limited to 4 calls per hour) is only fetched while you configure the integration and is cached for 15 minutes. Each Home Assistant restart or integration reload triggers one immediate update, so frequent restarts use up the hourly budget faster.

**Pollen and the DWD station** come from the dashboard backends and update every **10 minutes** (`DEFAULT_SCAN_INTERVAL` in `const.py`), independent of the climate sensors. The backends only refresh every 10 minutes themselves. Turning Pollen off cuts 8 requests per cycle, DWD cuts 5. Fan-out is capped at 4 concurrent requests.

### When a data source stops

If a pollen or DWD value stops arriving (fetch error, or the backend answers without a value), the log shows **one warning per series** and one info message once it is back. The last value is **kept for up to 3 hours** (`EXTRAS_KEEP_FOR` in `const.py`), so short gaps do not disturb automations; such a value carries a `kept_since` attribute. After that the entity goes `unavailable`, so a longer outage stays visible. *Niederschlag heute* is never kept past midnight. Kept values do not survive a Home Assistant restart.

### When a climate sensor is replaced

The platform swaps sensor hardware now and then. The new sensor keeps the name (e.g. `0101-013-21`) but gets a new id, and the old id answers HTTP 404 from then on. When a selected sensor answers 404, the integration looks for its successor in the sensor list: **same name, same kind (climate/wind), within ~50 m**. If it finds one, it switches over by itself — entity IDs, history and customisations stay, and a notification names the replaced sensors. Values from then on come from the new hardware.

If there is no successor (the sensor was removed, or a sensor of that name now reports from another spot), its entities stay `unavailable` and a notice under **Settings → Repairs** asks you to pick another sensor under *Configure*.

---

## API usage

| Source | Host | Endpoint | Auth |
|---|---|---|---|
| Climate sensors | `api.smartmannheim.de` ([docs](https://api.smartmannheim.de/doc)) | `GET /climate/sensors`, `GET /climate/measurements/{id}` | none (rate-limited) |
| Pollenflug | `dashboard.mvvsmartcities.com` | `POST /api/timeseriesanalyticsindicator` | public dashboard token, accountId `62f26d3370b56edf0044eaf2` |
| DWD-Station Mannheim | `dashboard.mvvsmartcities.com` | `POST /api/timeseriesanalyticsindicator` | public dashboard token, accountId `6233165a7faac33eade2c539` |

The climate API is official and documented. Pollen and the DWD station aren't part of it, so they still use the dashboard backends: each dashboard's public token (the same the public web app uses) is passed as the `id` query parameter and hardcoded in `const.py`. Those backends are **not officially documented** — the provider can change shape or revoke access at any time.

---

## Station metadata catalog

`custom_components/smartmannheim_klima/station_metadata.json` is a snapshot of the official Mannheim climate-network metadata catalog (211 stations × 80+ attributes per station). It enriches devices and entities with altitude, Local Climate Zone, commissioning date and per-sensor measurement heights. It is matched by sensor code, so it covers the `0101-…` sensors but only a few of the newer `23xxLH/LW` ones, and none installed from 2025 on (`25xxLH/LW`, replaced sensors): the catalog was last updated in March 2024. Smart City Mannheim is reviewing a new edition ("Metadatenkatalog light", about 510 locations), expected in January 2027.

The snapshot is static and was generated from the official Metadatenkatalog Klimamessnetz on the Smart City Mannheim open-data portal, available as [xlsx](https://opendata.smartmannheim.de/dataset/23c48b6a-42b6-44f1-8756-5e83340a6a0a/resource/6ecbb67f-6564-4a46-9c26-a99e6ad5a0c2/download/metadatenkatalog_ma_klimamessnetz.xlsx) (used for the snapshot) and [PDF](https://opendata.smartmannheim.de/dataset/23c48b6a-42b6-44f1-8756-5e83340a6a0a/resource/66930764-9839-40b8-8af4-e76fb8ee3ac0/download/metadatenkatalog_ma_klimamessnetz.pdf). It is not refreshed automatically; after upstream catalog changes it has to be regenerated from the latest xlsx and committed.

### Sensor snapshot

`custom_components/smartmannheim_klima/sensor_snapshot.json` is generated by `scripts/build_sensor_snapshot.py` (usage in the script) and contains:

- the official sensor list (fallback for the 0.2 → 0.3 migration when the API is unreachable),
- street addresses, keyed by location — the official API has none; they power address search and device names. They come from the old dashboard's station map; locations it has no address for get one from the device list of the climate dashboard 2.0 where that names one. About a third of the locations still have none and show their sensor codes instead,
- the mapping from old dashboard stations to official sensors used by the migration.

Rebuilding keeps the addresses and migration entries of the previous snapshot (the latter only while their sensors still exist): installs store the coordinates they were set up with, so a sensor whose position shifted slightly would otherwise lose its address as device name.

---

## License

MIT for the integration code.

Data © Stadt Mannheim / Smart City Mannheim GmbH, provided under the [Data License Germany – Attribution – Version 2.0](https://www.govdata.de/dl-de/by-2-0). Pollen and DWD-station data is from the *Deutscher Wetterdienst*.
