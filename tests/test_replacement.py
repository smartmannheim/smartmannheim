"""Following swapped sensors: 404 → successor with the same name, or a notice."""
from __future__ import annotations

import copy
from datetime import timedelta
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.smartmannheim_klima.api import SensorNotFoundError
from custom_components.smartmannheim_klima.const import (
    CONF_INCLUDE_DWD,
    CONF_INCLUDE_POLLEN,
    CONF_STATIONS,
    DOMAIN,
    ISSUE_SENSOR_REMOVED,
)
from custom_components.smartmannheim_klima.helpers import get_stations
from custom_components.smartmannheim_klima.official import (
    apply_replacements,
    find_replacement,
    location_key,
    normalize_sensors,
    plan_replacements,
)
from custom_components.smartmannheim_klima.replacement import plan_unique_ids

from .common import load_fixture, sensor

API = "custom_components.smartmannheim_klima.api.SmartMannheimClient"
EXTRAS_UPDATE = (
    "custom_components.smartmannheim_klima.coordinator."
    "ExtrasCoordinator._async_update_data"
)
ROWS = load_fixture("measurements_climate.json")["data"]
OLD = sensor("0101-001-21")
NEW_ID = "740aa87d-b93b-459c-b0e2-509eb0088be9"


def _payload(*, successor: bool = True, keep_old: bool = False) -> dict:
    """Sensor list after the swap: the old id is gone, a new one took over."""
    raw = copy.deepcopy(load_fixture("sensors.json"))
    old_raw = next(s for s in raw["sensors"] if s["id"] == OLD["sensorId"])
    if not keep_old:
        raw["sensors"].remove(old_raw)
    if successor:
        raw["sensors"].append({**old_raw, "id": NEW_ID, "paramSet": 2})
    raw["sensorCount"] = len(raw["sensors"])
    return raw


def _new() -> dict:
    return next(s for s in normalize_sensors(_payload()) if s["sensorId"] == NEW_ID)


# --- pure planning ---------------------------------------------------------


def test_successor_at_same_spot() -> None:
    assert find_replacement(OLD, normalize_sensors(_payload()))["sensorId"] == NEW_ID


def test_successor_must_match_kind_and_place() -> None:
    new = _new()
    wind = {**new, "params": sensor("0101-001-31")["params"]}
    assert find_replacement(OLD, [wind]) is None
    # 0101-016-21 reappeared ~84 m away, at another station: not a successor.
    far = {**new, "coordinates": [OLD["coordinates"][0] + 0.00115, OLD["coordinates"][1]]}
    assert find_replacement(OLD, [far]) is None
    near = {**new, "coordinates": [OLD["coordinates"][0] + 0.00006, OLD["coordinates"][1]]}
    assert find_replacement(OLD, [near]) is near
    assert find_replacement(OLD, [{**new, "coordinates": None}]) is None
    assert find_replacement(OLD, [{**new, "name": "0101-002-21"}]) is None


def test_plan_replacements() -> None:
    wind = sensor("0101-001-31")
    gone = sensor("T-002")
    available = normalize_sensors(_payload())
    available = [s for s in available if s["sensorId"] != gone["sensorId"]]
    replacements, unresolved = plan_replacements(
        [OLD, wind, gone], {OLD["sensorId"], gone["sensorId"]}, available
    )
    assert {k: v["sensorId"] for k, v in replacements.items()} == {OLD["sensorId"]: NEW_ID}
    assert unresolved == [gone]

    # Still listed despite a 404: a hiccup, neither replaced nor reported.
    listed = normalize_sensors(_payload(keep_old=True))
    assert plan_replacements([OLD], {OLD["sensorId"]}, listed) == ({}, [])


def test_apply_replacements_drops_duplicates() -> None:
    new = _new()
    assert apply_replacements([OLD, new], {OLD["sensorId"]: new}) == [new]


def test_plan_unique_ids_moves_pin_only_when_spot_is_empty() -> None:
    wind = sensor("0101-001-31")
    moved = {**_new(), "coordinates": [8.47507, 49.49631]}
    old_key, new_key = location_key(OLD), location_key(moved)
    uids = {
        f"{DOMAIN}_{OLD['sensorId']}_temperature",
        f"{DOMAIN}_{wind['sensorId']}_averageWindSpeed",
        f"{DOMAIN}_{old_key}_location",
    }
    replacements = {OLD["sensorId"]: moved}

    # The wind sensor stays at the old spot, so its pin stays too.
    uid_map, to_move = plan_unique_ids(uids, [OLD, wind], [moved, wind], replacements)
    assert uid_map == {
        f"{DOMAIN}_{OLD['sensorId']}_temperature": f"{DOMAIN}_{NEW_ID}_temperature"
    }
    assert to_move == {f"{DOMAIN}_{OLD['sensorId']}_temperature"}

    uid_map, to_move = plan_unique_ids(uids, [OLD], [moved], replacements)
    assert uid_map[f"{DOMAIN}_{old_key}_location"] == f"{DOMAIN}_{new_key}_location"
    assert f"{DOMAIN}_{old_key}_location" in to_move


# --- setup -----------------------------------------------------------------


def _entry(stations: list[dict]) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        version=2,
        data={CONF_STATIONS: stations, CONF_INCLUDE_POLLEN: False, CONF_INCLUDE_DWD: False},
    )


class FakeApi:
    """Measurements per sensor id; ids in `gone` answer 404."""

    def __init__(self, payload: dict, gone: set[str]) -> None:
        self.payload = payload
        self.gone = gone
        self.calls: list[str] = []
        self.list_calls = 0

    async def get_measurements(self, sensor_id: str) -> list[dict]:
        self.calls.append(sensor_id)
        if sensor_id in self.gone:
            raise SensorNotFoundError(sensor_id)
        return ROWS

    async def list_sensors(self) -> dict:
        self.list_calls += 1
        return self.payload


def _patched(api: FakeApi):
    return (
        patch(f"{API}.get_measurements", side_effect=api.get_measurements),
        patch(f"{API}.list_sensors", side_effect=api.list_sensors),
        patch(EXTRAS_UPDATE, return_value={"pollen": {}, "dwd": {}}),
    )


async def test_swapped_sensor_followed_at_setup(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-09-23T08:05:00+00:00")
    entry = _entry([OLD])
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    old_entity = ent_reg.async_get_or_create(
        "sensor", DOMAIN, f"{DOMAIN}_{OLD['sensorId']}_temperature",
        config_entry=entry, suggested_object_id="klima_temperatur",
    )

    api = FakeApi(_payload(), {OLD["sensorId"]})
    p1, p2, p3 = _patched(api)
    with p1, p2, p3:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    # Same entity id, now fed by the new sensor; only the new one refetched.
    assert ent_reg.async_get(old_entity.entity_id).unique_id == f"{DOMAIN}_{NEW_ID}_temperature"
    assert hass.states.get(old_entity.entity_id).state == "13.4"
    assert api.calls == [OLD["sensorId"], NEW_ID]
    assert [s["sensorId"] for s in get_stations(entry)] == [NEW_ID]
    # No reload (it would refetch): the entry changed before its update
    # listener existed.
    await hass.async_block_till_done()
    assert api.calls == [OLD["sensorId"], NEW_ID]
    assert not ir.async_get(hass).async_get_issue(
        DOMAIN, f"{ISSUE_SENSOR_REMOVED}_{entry.entry_id}"
    )


async def test_sensor_without_successor_raises_issue(hass: HomeAssistant) -> None:
    entry = _entry([OLD])
    entry.add_to_hass(hass)
    api = FakeApi(_payload(successor=False), {OLD["sensorId"]})
    p1, p2, p3 = _patched(api)
    with p1, p2, p3:
        # The only sensor is gone; setup still finishes so the user is told.
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, f"{ISSUE_SENSOR_REMOVED}_{entry.entry_id}"
    )
    assert issue is not None
    assert issue.translation_placeholders == {"sensors": "0101-001-21"}
    assert get_stations(entry) == [OLD]

    # Checked once per setup: later updates don't fetch the list again.
    with p1, p2, p3:
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=11))
        await hass.async_block_till_done(wait_background_tasks=True)
    assert api.list_calls == 1

    # Removing the integration clears the notice.
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not ir.async_get(hass).async_get_issue(
        DOMAIN, f"{ISSUE_SENSOR_REMOVED}_{entry.entry_id}"
    )


async def test_swap_while_running_reloads(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-09-23T08:05:00+00:00")
    entry = _entry([OLD])
    entry.add_to_hass(hass)
    api = FakeApi(_payload(keep_old=True), set())
    p1, p2, p3 = _patched(api)
    with p1, p2, p3:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        ent_reg = er.async_get(hass)
        entity_id = ent_reg.async_get_entity_id(
            "sensor", DOMAIN, f"{DOMAIN}_{OLD['sensorId']}_temperature"
        )
        assert api.list_calls == 0

        # The hardware is swapped between two updates.
        api.payload, api.gone = _payload(), {OLD["sensorId"]}
        freezer.tick(timedelta(minutes=11))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        # The entry change reloads it.
        await hass.async_block_till_done()

    assert [s["sensorId"] for s in get_stations(entry)] == [NEW_ID]
    assert ent_reg.async_get(entity_id).unique_id == f"{DOMAIN}_{NEW_ID}_temperature"
    assert hass.states.get(entity_id).state == "13.4"
