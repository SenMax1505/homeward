"""Homeward Pool: Pumpe, Heizung, Hubboden und Licht über normale Home-Assistant-Aktionen.

Einstellung: siehe homeward_pool.yaml im Ordner "packages". Jede Angabe außer pump ist freiwillig.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, Optional

from .controller import Action, PoolConfig, PoolController, PoolInputs
from ..homeward_heating.controller import parse_time

DOMAIN = "homeward_pool"
STATUS_ENTITY = "sensor.homeward_pool_status"
_LOGGER = logging.getLogger(__name__)
_BAD = ("unavailable", "unknown", "none", "")


class Runtime:
    def __init__(self, conf: Dict[str, Any], controller: PoolController):
        self.conf = conf
        self.controller = controller
        self.interval = int(conf.get("interval", 30))


def parse_config(conf: Dict[str, Any]) -> Runtime:
    if not isinstance(conf, dict) or "pump" not in conf:
        raise ValueError("pump fehlt")
    f = conf.get("floor") or {}
    cfg = PoolConfig(
        min_run_hours=float(conf.get("min_run_hours", 6)),
        deadline=parse_time(conf.get("deadline", "20:00")),
        pump_w=float(conf.get("pump_w", 800)),
        heat_w=float(conf.get("heat_w", 3000)),
        target_temp=float(conf.get("target_temp", 28)),
        frost_temp=float(conf.get("frost_temp", 3)),
        floor_close_at=parse_time(f["close_at"]) if f.get("close_at") else None,
        floor_open_at=parse_time(f["open_at"]) if f.get("open_at") else None,
        floor_closed_pos=int(f.get("closed_position", 100)),
        floor_open_pos=int(f.get("open_position", 0)),
    )
    if not 0 <= cfg.floor_closed_pos <= 100 or not 0 <= cfg.floor_open_pos <= 100:
        raise ValueError("Positionen müssen 0 bis 100 sein")
    if not 5 <= int(conf.get("interval", 30)) <= 600:
        raise ValueError("interval muss zwischen 5 und 600 Sekunden liegen")
    if (f.get("close_at") or f.get("open_at")) and "entity" not in f:
        raise ValueError("floor.entity fehlt")
    return Runtime(conf, PoolController(cfg))


def _num(state) -> Optional[float]:
    if state is None or str(state.state).lower() in _BAD:
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _on(state) -> Optional[bool]:
    if state is None or str(state.state).lower() in _BAD:
        return None
    return str(state.state).lower() == "on"


async def run_tick(hass, rt: Runtime, now) -> Dict[str, Any]:
    c, st = rt.conf, hass.states.get
    inputs = PoolInputs(
        surplus_w=_num(st(c["surplus"])) if c.get("surplus") else None,
        outside_temp=_num(st(c["outside_temp"])) if c.get("outside_temp") else None,
        water_temp=_num(st(c["water_temp"])) if c.get("water_temp") else None,
        pump_on=_on(st(c["pump"])),
        swimming=bool(_on(st(c["swimming"]))) if c.get("swimming") else False,
    )
    res = rt.controller.step(now, inputs)
    call = hass.services.async_call
    for a in res.actions:
        try:
            if a.kind in ("pump_on", "pump_off"):
                await call("switch", "turn_on" if a.kind == "pump_on" else "turn_off", {"entity_id": c["pump"]}, blocking=True)
            elif a.kind in ("heat_on", "heat_off") and c.get("heating"):
                await call("switch", "turn_on" if a.kind == "heat_on" else "turn_off", {"entity_id": c["heating"]}, blocking=True)
            elif a.kind == "floor":
                await call("cover", "set_cover_position", {"entity_id": c["floor"]["entity"], "position": int(a.value)}, blocking=True)
            elif a.kind == "light_off" and c.get("light"):
                await call("light", "turn_off", {"entity_id": c["light"]}, blocking=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Homeward Pool: %s fehlgeschlagen: %s", a.kind, err)
    hass.states.async_set(STATUS_ENTITY, res.status, {"friendly_name": "Homeward Pool", "laufzeit_heute_h": res.run_hours_today})
    return {"status": res.status, "actions": [(a.kind, a.value) for a in res.actions]}


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (KeyError, ValueError, TypeError) as err:
        _LOGGER.error("Homeward Pool: Einstellung fehlerhaft: %s", err)
        return False
    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.util import dt as dt_util

    async def _tick(_now=None):
        try:
            await run_tick(hass, rt, dt_util.now())
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Homeward Pool: Durchlauf fehlgeschlagen")

    async_track_time_interval(hass, _tick, timedelta(seconds=rt.interval))
    hass.async_create_task(_tick())
    return True
