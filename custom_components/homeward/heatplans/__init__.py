"""Homeward Heizpläne je Bereich. Einstellung siehe packages/homeward_heizplaene.yaml.

Aktionen: homeward_heatplans.select (area, plan; "aus" = Bereich nicht steuern), .combine (name).
In Apple Home und Homey über Skripte aus dem Beispielpaket. Nicht an echten Geräten getestet.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from .plans import OFF, Scheduler, parse_config

DOMAIN = "homeward_heatplans"
_LOGGER = logging.getLogger(__name__)


async def apply(hass, scheduler: Scheduler, minute: int, weekend: bool) -> None:
    for entity, temp in scheduler.due(minute, weekend).items():
        if getattr(hass.states.get(entity), "state", None) in (None, "unavailable", "unknown"):
            continue                             # später noch einmal versuchen
        await hass.services.async_call("climate", "set_temperature", {"entity_id": entity, "temperature": temp}, blocking=True)
        scheduler.applied[entity] = temp
    for area, plan in scheduler.selection.items():
        hass.states.async_set("sensor.homeward_heizplan_" + area, plan, {"friendly_name": "Heizplan " + area})


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as err:
        _LOGGER.error("Homeward Heizpläne: Einstellung fehlerhaft: %s", err)
        return False

    from datetime import timedelta
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.helpers.storage import Store
    from homeassistant.util import dt

    store = Store(hass, 1, DOMAIN)
    scheduler = Scheduler(rt, await store.async_load())

    async def run(_now=None):
        now = dt.now()
        await apply(hass, scheduler, now.hour * 60 + now.minute, now.weekday() >= 5)

    async def change(job, *args):
        try:
            job(*args)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await store.async_save(scheduler.selection)
        await run()

    async def select(call):
        await change(scheduler.select, call.data.get("area"), call.data.get("plan"))

    async def combine(call):
        await change(scheduler.combine, call.data.get("name"))

    hass.services.async_register(DOMAIN, "select", select)
    hass.services.async_register(DOMAIN, "combine", combine)
    async_track_time_interval(hass, run, timedelta(minutes=1))
    await run()
    return True
