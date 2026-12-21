"""Build custom_components/smartmannheim_klima/sensor_snapshot.json.

Usage::

    curl -o sensors.json https://api.smartmannheim.de/climate/sensors
    curl -o dashboard_stations.json -X POST -H 'Content-Type: application/json' \\
      'https://apps.mvvsmartcities.com/api/dashboarddata?accountId=6233165a7faac33eade2c539&id=268b1470-a99b-4244-942e-d8fbdba033ab' \\
      -d '{"appId":"268b1470-a99b-4244-942e-d8fbdba033ab","dashboardTemplateTileId":"3a1e9ee5-9d72-4727-8832-9d46fc8c0395"}'
    curl -o assets.json \
      'https://cockpit.mvvsmartcities.com/api/assets?token=161fed3c046e441d'
    python scripts/build_sensor_snapshot.py sensors.json dashboard_stations.json assets.json

``assets.json`` (the device list of the climate dashboard 2.0, embedded at
smartmannheim.de) is optional.

The snapshot holds:
  * the official sensor list (offline fallback for the 0.2 → 0.3 migration),
  * street addresses from the legacy dashboard, keyed by location (the
    official API has none; they keep address search working). Addresses
    of the previous snapshot are kept: installs store the coordinates
    they were set up with, so a sensor whose position shifted since then
    would otherwise lose its address as device name. Locations still
    without an address get one from the climate dashboard 2.0 device list
    when it names one there (the more complete variant if several),
  * ``legacy``: old dashboard ``locationId`` → official sensor per role.
    Entries of the previous snapshot whose sensors still exist are kept,
    so 0.2.x installs still migrate after the dashboard drops a location.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "custom_components" / "smartmannheim_klima"

spec = importlib.util.spec_from_file_location("official", PKG / "official.py")
official = importlib.util.module_from_spec(spec)
spec.loader.exec_module(official)


# A city alone (optionally with postcode) names no location. Only applied
# to the climate dashboard 2.0: the old dashboard's "68259 Mannheim" style
# addresses stay, since installs already use them as device names.
_CITY_ONLY = re.compile(r"^(\d{5} )?(Mannheim|Ludwigshafen am Rhein)$")


def _clean(text: str | None, *, city_only: bool = True) -> str | None:
    """Usable address text, or None.

    The old dashboard fills missing parts with the literal ``undefined``
    (``undefined undefined, undefined undefined``). Short forms like ``E4``
    are fine: Mannheim's city centre is addressed by Quadrate.
    """
    text = " ".join((text or "").split()).strip(" ,")
    if not text or "undefined" in text.lower():
        return None
    if not city_only and _CITY_ONLY.match(text):
        return None
    return text


def _address(station: dict) -> str | None:
    return _clean(station.get("address"))


def _asset_addresses(
    assets_path: str | None, sensors: list[dict]
) -> dict[str, str]:
    """Location key → address from the climate dashboard 2.0 device list."""
    if not assets_path:
        return {}
    devices = json.loads(Path(assets_path).read_text(encoding="utf-8"))["devices"]
    by_id = {d["deviceId"]: d for d in devices}
    found: dict[str, set[str]] = {}
    for sensor in sensors:
        if not sensor.get("coordinates"):
            continue
        addr = _clean((by_id.get(sensor["sensorId"]) or {}).get("address"), city_only=False)
        if addr:
            found.setdefault(official.location_key(sensor), set()).add(addr)
    # Several sensors at one spot may name it differently ("E4" and
    # "E4 1-3, 68159 Mannheim"): take the more complete one.
    return {key: max(addrs, key=lambda a: (len(a), a)) for key, addrs in found.items()}


def main(sensors_path: str, dashboard_path: str, assets_path: str | None = None) -> None:
    raw = json.loads(Path(sensors_path).read_text(encoding="utf-8"))
    dashboard = json.loads(Path(dashboard_path).read_text(encoding="utf-8"))
    sensors = official.normalize_sensors(raw)

    target = PKG / "sensor_snapshot.json"
    previous_snapshot = (
        json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    )
    previous: dict[str, str] = {
        key: addr
        for key, addr in (previous_snapshot.get("addresses") or {}).items()
        if _clean(addr)
    }

    addresses: dict[str, str] = {}
    legacy: dict[str, dict[str, str | None]] = {}
    for st in dashboard:
        coords = (st.get("location") or {}).get("coordinates")
        addr = _address(st)
        if addr and coords:
            key = official.location_key({"sensorId": "", "coordinates": coords})
            addresses.setdefault(key, addr)
        roles = official.match_legacy_station(st.get("name"), coords, sensors)
        if any(roles.values()):
            legacy[st["locationId"]] = roles

    kept = 0
    for key, addr in previous.items():
        if key not in addresses:
            addresses[key] = addr
            kept += 1
    # Only fills gaps: where the dashboards disagree, the old one stays,
    # so device names don't change.
    from_assets = 0
    for key, addr in _asset_addresses(assets_path, sensors).items():
        if key not in addresses:
            addresses[key] = addr
            from_assets += 1
    known = {s["sensorId"] for s in sensors}
    kept_legacy = 0
    for loc, roles in (previous_snapshot.get("legacy") or {}).items():
        live = {kind: sid if sid in known else None for kind, sid in roles.items()}
        if loc not in legacy and any(live.values()):
            legacy[loc] = live
            kept_legacy += 1

    out = {
        "generated_at": date.today().isoformat(),
        "sources": [
            "https://api.smartmannheim.de/climate/sensors",
            "https://apps.mvvsmartcities.com/api/dashboarddata (map tile)",
        ]
        + (["https://cockpit.mvvsmartcities.com/api/assets (climate dashboard 2.0)"]
           if assets_path else []),
        # Raw /climate/sensors shape; normalised on load (much smaller than
        # repeating every parameter list per sensor).
        "api": {
            "sensorCount": raw.get("sensorCount"),
            "sensors": [
                {k: s[k] for k in ("id", "name", "position", "paramSet") if k in s}
                for s in raw.get("sensors") or []
            ],
            "paramSets": raw.get("paramSets") or [],
        },
        "addresses": addresses,
        "legacy": legacy,
    }
    target.write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    unmatched = [st.get("name") for st in dashboard if st["locationId"] not in legacy]
    print(f"{len(sensors)} sensors, {len(addresses)} addresses ({kept} kept from the "
          f"previous snapshot, {from_assets} from the climate dashboard 2.0), "
          f"{len(legacy)} legacy stations mapped ({kept_legacy} kept, "
          f"{len(dashboard)} on the dashboard) -> {target}")
    if unmatched:
        print("unmatched:", ", ".join(map(str, unmatched)))


if __name__ == "__main__":
    main(*sys.argv[1:4])
