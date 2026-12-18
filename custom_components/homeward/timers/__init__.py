"""Homeward Zeitschaltuhr. Einstellung: homeward: timers: devices: [switch.x, valve.y]

Aktionen: homeward_timers.on_for (entity, minutes), .off (entity), .save_plan (entity, start, minutes, days, id),
.delete_plan (id), .get. Nicht an echten Geräten getestet.
"""

from __future__ import annotations

import logging

from .clock import Clock

DOMAIN = "homeward_timers"
_LOGGER = logging.getLogger(__name__)
GONE = (None, "unavailable", "unknown")


def state_of(hass, entity):
    return getattr(hass.states.get(entity), "state", None)


async def switch(hass, entity, on: bool) -> bool:
    if state_of(hass, entity) in GONE:
        return False
    if entity.startswith("valve."):
        domain, action = "valve", "open_valve" if on else "close_valve"
    else:
        domain, action = entity.split(".")[0], "turn_on" if on else "turn_off"
    await hass.services.async_call(domain, action, {"entity_id": entity}, blocking=True)
    return True


async def tick(hass, clock: Clock, now) -> bool:
    changed = False
    for entity in clock.starting(now):
        changed = True
        await switch(hass, entity, True)
    for entity in clock.expired(now):
        if await switch(hass, entity, False):       # sonst später noch einmal versuchen
            del clock.running[entity]
            changed = True
    return changed


def view(hass, clock: Clock):
    def name(e):
        state = hass.states.get(e)
        return (getattr(state, "attributes", None) or {}).get("friendly_name") or e
    return {"devices": [{"entity": e, "name": name(e), "until": clock.running.get(e)} for e in clock.devices],
            "plans": clock.plans}


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    from datetime import timedelta
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.helpers.storage import Store
    from homeassistant.util import dt

    store = Store(hass, 1, DOMAIN)
    try:
        clock = Clock((conf or {}).get("devices"), await store.async_load())
    except (ValueError, TypeError, KeyError, AttributeError) as err:
        _LOGGER.error("Homeward Zeitschaltuhr: Einstellung fehlerhaft: %s", err)
        return False

    async def run(_now=None):
        if await tick(hass, clock, dt.now()):
            await store.async_save(clock.data())

    async def change(job):
        try:
            job()
        except (ValueError, TypeError, KeyError) as err:
            raise HomeAssistantError(str(err)) from err
        await store.async_save(clock.data())

    async def on_for(call):
        entity = call.data.get("entity")
        await change(lambda: clock.on_for(entity, call.data.get("minutes"), dt.now()))
        await switch(hass, entity, True)

    async def off(call):
        entity = call.data.get("entity")
        if entity not in clock.devices:
            raise HomeAssistantError("Gerät nicht freigegeben")
        await switch(hass, entity, False)
        await change(lambda: clock.running.pop(entity, None))

    async def save_plan(call):
        d = call.data
        await change(lambda: clock.save_plan(d.get("entity"), d.get("start"), d.get("minutes"), d.get("days"), d.get("id")))

    async def delete_plan(call):
        await change(lambda: clock.delete_plan(call.data.get("id")))

    async def get(call):
        return view(hass, clock)

    for name, func in (("on_for", on_for), ("off", off), ("save_plan", save_plan), ("delete_plan", delete_plan)):
        hass.services.async_register(DOMAIN, name, func)
    hass.services.async_register(DOMAIN, "get", get, supports_response=SupportsResponse.ONLY)
    async_track_time_interval(hass, run, timedelta(seconds=20))
    await run()
    return True
