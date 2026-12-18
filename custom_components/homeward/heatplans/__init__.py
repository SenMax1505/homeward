"""Homeward Heizpläne je Bereich. Einstellung siehe packages/homeward_heizplaene.yaml.

Aktionen: homeward_heatplans.select (area, plan; "aus" = Bereich nicht steuern), .combine (name).
In Apple Home und Homey über Skripte aus dem Beispielpaket. Nicht an echten Geräten getestet.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from .editor import Editor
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
        parse_config(conf)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as err:
        _LOGGER.error("Homeward Heizpläne: Einstellung fehlerhaft: %s", err)
        return False

    from datetime import timedelta
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.helpers.storage import Store
    from homeassistant.util import dt

    store = Store(hass, 1, DOMAIN)
    saved = await store.async_load() or {}
    if "selection" not in saved:                      # erste Fassung speicherte nur die Auswahl
        saved = {"selection": saved, "changes": {}}
    editor = Editor(conf, saved.get("changes"), saved.get("selection"))

    async def run(_now=None):
        now = dt.now()
        await apply(hass, editor.scheduler, now.hour * 60 + now.minute, now.weekday() >= 5)

    async def change(job, *args):
        try:
            job(*args)
        except (ValueError, TypeError, KeyError, IndexError) as err:
            raise HomeAssistantError(str(err)) from err
        await store.async_save({"selection": editor.scheduler.selection, "changes": editor.changes})
        await run()

    def data(call, *keys):
        return [call.data.get(k) for k in keys]

    async def select(call):
        await change(editor.scheduler.select, *data(call, "area", "plan"))

    async def combine(call):
        await change(editor.scheduler.combine, call.data.get("name"))

    async def set_room(call):
        await change(editor.set_room, *data(call, "area", "plan", "room", "points"))

    async def new_plan(call):
        await change(editor.new_plan, *data(call, "area", "name", "based_on"))

    async def delete_plan(call):
        await change(editor.delete_plan, *data(call, "area", "plan"))

    async def get(call):
        return editor.view()

    for name, func in (("select", select), ("combine", combine), ("set_room", set_room), ("new_plan", new_plan),
                       ("delete_plan", delete_plan)):
        hass.services.async_register(DOMAIN, name, func)
    hass.services.async_register(DOMAIN, "get", get, supports_response=SupportsResponse.ONLY)
    async_track_time_interval(hass, run, timedelta(minutes=1))
    await run()
    return True
