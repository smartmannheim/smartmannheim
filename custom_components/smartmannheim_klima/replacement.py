"""Follow swapped sensors: a 404 for a selected sensor → its successor.

The platform replaces hardware now and then (e.g. six stations on
2026-12-14/18). The new sensor keeps the name but gets a new id, so the
old one answers 404 for good. When a successor is found (see
``official.find_replacement``), the selection and the entities' unique ids
move over to it: entity ids, history and customisations stay. Otherwise a
repair issue asks the user to pick another sensor.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .api import SmartMannheimClient, SmartMannheimError
from .const import CONF_STATIONS, DOMAIN, ISSUE_SENSOR_REMOVED
from .helpers import async_get_sensors
from .official import apply_replacements, location_key, plan_replacements, short_name

_LOGGER = logging.getLogger(__name__)


@dataclass
class Resolution:
    """Outcome of one check of the missing sensors."""

    sensors: list[dict[str, Any]]
    replacements: dict[str, dict[str, Any]] = field(default_factory=dict)
    unresolved: list[dict[str, Any]] = field(default_factory=list)

    @property
    def settled(self) -> set[str]:
        """Missing sensors dealt with: replaced or reported to the user."""
        return set(self.replacements) | {s["sensorId"] for s in self.unresolved}


def issue_id(entry: ConfigEntry) -> str:
    return f"{ISSUE_SENSOR_REMOVED}_{entry.entry_id}"


async def async_resolve_missing(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: SmartMannheimClient,
    selected: list[dict[str, Any]],
    missing: set[str],
) -> Resolution | None:
    """Replace or report the selected sensors the API no longer knows.

    Updates the config entry (which reloads it once its update listener
    is registered) and the entity registry. Returns None when the sensor
    list can't be fetched, so the caller can try again later.
    """
    try:
        available = await async_get_sensors(hass, client)
    except SmartMannheimError as err:
        _LOGGER.warning("Could not check for replaced sensors: %s", err)
        return None

    replacements, unresolved = plan_replacements(selected, missing, available)
    result = Resolution(selected, replacements, unresolved)
    _update_issue(hass, entry, unresolved)
    if not replacements:
        return result

    result.sensors = apply_replacements(selected, replacements)
    _migrate_entities(hass, entry, selected, result.sensors, replacements)
    _update_entry(hass, entry, replacements)
    _notify(hass, entry, selected, replacements)
    return result


def _update_issue(
    hass: HomeAssistant, entry: ConfigEntry, unresolved: list[dict[str, Any]]
) -> None:
    if not unresolved:
        ir.async_delete_issue(hass, DOMAIN, issue_id(entry))
        return
    names = ", ".join(sorted(short_name(s["name"]) for s in unresolved))
    _LOGGER.warning(
        "Climate sensor(s) %s no longer exist in the official API and have no "
        "successor; select other sensors under Configure",
        names,
    )
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id(entry),
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_SENSOR_REMOVED,
        translation_placeholders={"sensors": names},
    )


def remove_issue(hass: HomeAssistant, entry: ConfigEntry) -> None:
    ir.async_delete_issue(hass, DOMAIN, issue_id(entry))


def plan_unique_ids(
    unique_ids: set[str],
    old_selection: list[dict[str, Any]],
    new_selection: list[dict[str, Any]],
    replacements: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], set[str]]:
    """Unique-id rewrites ``{old: new}`` and the ids that must move device.

    Sensor entities follow their sensor. A location's map pin follows the
    sensor only if it moved and nothing selected is left at the old spot.
    """
    uid_map: dict[str, str] = {}
    moved: set[str] = set()
    remaining = {location_key(s) for s in new_selection}
    by_id = {s["sensorId"]: s for s in old_selection}
    for old_id, new in replacements.items():
        old_prefix, new_prefix = f"{DOMAIN}_{old_id}_", f"{DOMAIN}_{new['sensorId']}_"
        old_key, new_key = location_key(by_id[old_id]), location_key(new)
        for uid in unique_ids:
            if uid.startswith(old_prefix):
                uid_map[uid] = new_prefix + uid[len(old_prefix):]
                if old_key != new_key:
                    moved.add(uid)
        old_pin, new_pin = f"{DOMAIN}_{old_key}_location", f"{DOMAIN}_{new_key}_location"
        if old_key != new_key and old_key not in remaining and old_pin in unique_ids:
            uid_map[old_pin] = new_pin
            moved.add(old_pin)
    return uid_map, moved


def _migrate_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    old_selection: list[dict[str, Any]],
    new_selection: list[dict[str, Any]],
    replacements: dict[str, dict[str, Any]],
) -> None:
    ent_reg = er.async_get(hass)
    entries = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    uid_map, moved = plan_unique_ids(
        {e.unique_id for e in entries}, old_selection, new_selection, replacements
    )
    for entity in entries:
        new_uid = uid_map.get(entity.unique_id)
        if new_uid is None:
            continue
        if ent_reg.async_get_entity_id(entity.domain, DOMAIN, new_uid):
            # The successor was selected already and has its own entity.
            ent_reg.async_remove(entity.entity_id)
            continue
        changes: dict[str, Any] = {"new_unique_id": new_uid}
        if entity.unique_id in moved:
            # Setup re-attaches it to the device of its new location.
            changes["device_id"] = None
        ent_reg.async_update_entity(entity.entity_id, **changes)


@callback
def _update_entry(
    hass: HomeAssistant, entry: ConfigEntry, replacements: dict[str, dict[str, Any]]
) -> None:
    data = dict(entry.data)
    if CONF_STATIONS in data:
        data[CONF_STATIONS] = apply_replacements(list(data[CONF_STATIONS] or []), replacements)
    options = dict(entry.options)
    if CONF_STATIONS in options:
        options[CONF_STATIONS] = apply_replacements(
            list(options[CONF_STATIONS] or []), replacements
        )
    hass.config_entries.async_update_entry(entry, data=data, options=options)


def _notify(
    hass: HomeAssistant,
    entry: ConfigEntry,
    old_selection: list[dict[str, Any]],
    replacements: dict[str, dict[str, Any]],
) -> None:
    by_id = {s["sensorId"]: s for s in old_selection}
    names = sorted(short_name(by_id[old_id]["name"]) for old_id in replacements)
    for old_id, new in replacements.items():
        _LOGGER.info(
            "Climate sensor %s was replaced: %s → %s",
            short_name(new["name"]), old_id, new["sensorId"],
        )
    listed = ", ".join(names)
    persistent_notification.async_create(
        hass,
        f"Die Messtechnik von **{listed}** wurde ausgetauscht. Die Integration nutzt "
        "jetzt den neuen Sensor; Entitäten und Verlauf bleiben erhalten. Werte ab "
        "dem Tausch stammen vom neuen Gerät.\n\n"
        f"_The hardware of {listed} was replaced. The integration now uses the new "
        "sensor; entities and history are kept._",
        title="Smart City Mannheim: Sensor ersetzt",
        notification_id=f"{DOMAIN}_replaced_{entry.entry_id}",
    )
