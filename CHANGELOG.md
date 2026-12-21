# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.1] - 2026-12-21
### Fixed
- Climate sensors whose hardware was swapped are followed automatically.
  The platform gives a swapped sensor a new id under the same name, and
  the old id answers HTTP 404 for good, which left its entities
  `unavailable` with a single log warning (six stations on 2026-12-14/18,
  e.g. `0101-013-21`). On a 404 the integration now looks for a sensor
  with the same name and kind within ~50 m and switches to it: entity IDs
  and history stay, and a notification names the replaced sensors.
  Without a successor a repair notice asks to select another sensor.
- Locations for which the old dashboard has no address showed
  `undefined undefined, undefined undefined` in the sensor list and as
  device name (20 locations). They now fall back to the sensor codes.
- Setup no longer fails over and over when every selected sensor answers
  404 (e.g. a single selected sensor that was swapped): it now finishes,
  so the sensor can be replaced or reported.

### Changed
- Sensor snapshot rebuilt from the current sensor list and dashboard:
  829 sensors, addresses for new locations, and migration entries that
  pointed to removed sensors fixed. Rebuilding now keeps earlier
  addresses and still-valid migration entries.
- 26 more locations get a street address, taken from the device list of
  the new climate dashboard where the old dashboard has none. Existing
  addresses are not changed. Locations still without an address keep
  showing the sensor codes until the new metadata catalog is out.
- README points to the third-party integration ha-Umweltbundesamt as a
  way to get the Friedrichsring air-quality values back, explains
  replaced sensors, and notes which sensors the metadata catalog lacks.

## [0.4.0] - 2026-12-08
### Removed
- The air-quality device Mannheim Friedrichsring (LQI, PM₁₀, PM₂,₅, NO₂)
  and its *Luftqualitätsindex* option. The Smart City Mannheim platform
  stopped providing these values on 2026-12-03 and does not plan to
  resume (#10). On the first start after the update the device and its
  entities are removed, and a repair notice explains why. Pollen, the DWD
  station and the climate sensors are unaffected.

### Changed
- README points to the Umweltbundesamt air data API for anyone who wants
  the same station directly.

## [0.3.6] - 2026-12-06
### Changed
- Pollen / AQI / DWD values are kept for up to 3 hours when the backend
  stops delivering them, so short gaps no longer turn entities
  `unavailable`. A kept value carries a `kept_since` attribute; after
  3 hours the entity goes `unavailable` as before. *Niederschlag heute* is
  never kept past midnight.
- README: what happens when a data source stops, and where to find the
  air-quality station directly at the Umweltbundesamt.

## [0.3.5] - 2026-12-06
### Fixed
- Pollen / AQI / DWD indicators that stop delivering data now log one
  `warning` per outage instead of a `debug` message, so entities no longer
  go `unavailable` without a trace in the log. A backend answer carrying
  `indicator: null` and a `warning.code` (e.g. `NO_DATA_FOUND`) is a valid
  HTTP 200 and was previously not logged at all. Recovery is logged once at
  `info`, mirroring `ClimateCoordinator`.

## [0.3.4] - 2026-11-09
### Changed
- Manifest lists the integration category
  `weather_alerts.air_quality_pollen` for the HACS / Marketplace catalog.
- CI: `actions/checkout@v7` and `actions/setup-python@v7` (Node.js 24).

## [0.3.3] - 2026-11-04
### Fixed
- Import `TrackerEntity` from `homeassistant.components.device_tracker`
  instead of the deprecated `device_tracker.config_entry` alias, which
  is removed in Home Assistant 2027.6.

## [0.3.2] - 2026-10-20
### Changed
- Available in the HACS default repository: install via the HACS search,
  no custom repository needed.
- README: installation via HACS search, My Home Assistant buttons for
  HACS and setup.

## [0.3.1] - 2026-09-28
### Changed
- The repository moved to the `smartmannheim` GitHub organization:
  <https://github.com/smartmannheim/smartmannheim>. Documentation and
  issue tracker links in the manifest point to the new location. HACS
  picks up the move automatically; no action needed.
- Added @Joshua-lab-dev as codeowner.

## [0.3.0] - 2026-09-25
### Changed — official climate API
- Climate stations now use the official Smart City Mannheim API
  (`api.smartmannheim.de`) instead of the dashboard backend. You pick
  individual sensors (climate or wind); sensors at the same location
  share one device.
- **Rate limit:** the API allows 30 requests per hour, so climate
  sensors update every `max(10, 2 × sensors)` minutes — 5 sensors every
  10 minutes, 10 every 20. The setup screens show the interval, each
  sensor has an `update_interval_min` attribute, and a Repairs notice
  appears with more than 5 sensors.
- Pollen, air quality and the DWD station stay on the dashboard backends,
  with their own 10-minute coordinator.
- Search by sensor code or street; the list is sorted by distance from
  home. Street addresses come from a bundled snapshot because the API has
  none.
- Existing 0.2.x installs migrate automatically (config entry version 2):
  old stations are mapped to their official sensors and entities keep
  their entity IDs and history. A notification lists the new interval and
  any stations that couldn't be matched.
- A failed or empty fetch for one climate sensor keeps its last values
  (instead of blanking it for a whole interval) and logs the reason once
  as a warning. Values older than `max(60, 3 × interval)` minutes turn
  unavailable.

### Added
- New climate entities: air pressure, wind direction (enabled), dew
  point, min/max temperature, irradiance, gusts and gust direction
  (disabled by default).
- DWD station: "Niederschlag heute", the precipitation total since local
  midnight (summed by the backend, resets every night).
- `sensor_snapshot.json` and `scripts/build_sensor_snapshot.py`.
- Test suite (pytest-homeassistant-custom-component) and a GitHub
  Actions workflow running pytest, ruff, hassfest and HACS validation.

### Fixed
- DWD-Station wind speed was always unavailable: the series is now
  requested as `computeddata` instead of `timeseries`. Its unit is km/h,
  not m/s.
- Deselecting every station in the options flow no longer brings the
  original stations back.
- Choosing "Fertig" without any selected station no longer drops the
  user back into a broken menu; the option is hidden until something is
  picked.

### Changed
- Deselected stations and disabled data sources are removed together
  with their devices and entities.
- Shared config/options flow steps, device info and option helpers are
  no longer duplicated.
- README: updated setup steps and metadata-catalog notes.

## [0.2.1] - 2026-05-28
### Added
- "Alle Stationen anzeigen" / "Show all stations" button on the first
  setup screen and on the follow-up "Weitere Stationen hinzufügen?"
  menu, so the search step can be skipped entirely.
- Same option exposed at the top of the options flow.

### Changed
- First config-flow step is now a menu (Suchen / Alle anzeigen) instead
  of a search form, and the search-form copy no longer mentions
  "leave empty to list all stations".

## [0.2.0] - 2026-05-28
### Added
- Three new toggleable data sources, enabled by default for fresh installs:
  Pollenflug (DWD), Luftqualitätsindex Mannheim Friedrichsring (UBA) and
  Klimadaten DWD-Station Mannheim.
- Bundled 211-station metadata catalog snapshot
  (`station_metadata.json`).
- Station catalog is used to skip Temperature/Humidity/Wind sensors at
  stations that physically don't have them.
- Device cards and entity attributes now expose altitude, Local Climate
  Zone, commissioning date and per-sensor measurement heights when
  metadata is available.
- Options flow now has a top-level menu: "Stationen verwalten" vs
  "Zusätzliche Datenquellen" for toggling the new extras.
- `.gitignore` for Python build artefacts and macOS detritus.

### Changed
- `SmartMannheimCoordinator` data shape: top-level keys now are
  `stations`, `pollen`, `aqi`, `dwd` (was a bare locationId → readings
  map). Existing options/data on disk are unchanged.

## [0.1.2] - 2026-04-27
### Added
- Added documentation and issue tracker to manifest.

### Changed
- Renamed brands folder to brand for Home Assistant compatibility.

## [0.1.1] - 2026-04-27
### Added
- Initial changelog structure.
- Added section about API polling interval to README.
- Added details about API usage and authentication to README.
- Added icon for the integration in the brands folder.

### Changed
- Switched German translation from formal "Sie" to informal "du" for a friendlier tone.
- Fixed license reference in README to "Data License Germany – Attribution – Version 2.0".
- Unified update interval for all sensors to 10 minutes in the README entities table.
- Renamed integration from "Smart Mannheim Klimamessnetz" to "Smart City Mannheim".

## [0.1.0] - 2026-04-24
### Added
- First public release.
