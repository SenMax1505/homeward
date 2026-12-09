"""Homeward Heizung: Heizpläne, Abwesenheit und "Fenster offen" für Thermostate, lokal.

Gedacht für tado X über Matter: Die Zeitpläne der tado-Cloud gelten dort nicht, diese Logik
ersetzt sie. Sie schaltet nur über die normale Home-Assistant-Aktion climate.set_temperature.

Einstellung in configuration.yaml: siehe homeward_heating.yaml im Ordner "packages".
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, List

from .controller import Block, RoomController, Settings, WEEKDAYS, build_blocks

DOMAIN = "homeward_heating"
STATUS_ENTITY = "sensor.homeward_heating_status"
_LOGGER = logging.getLogger(__name__)


class Room:
    def __init__(self, name: str, climate: str, windows: List[str], blocks: List[Block], controller: RoomController):
        self.name = name
        self.climate = climate
        self.windows = windows
        self.blocks = blocks
        self.controller = controller


class Runtime:
    def __init__(self, interval: int, away_entity: str | None, away_states: List[str], rooms: List[Room]):
        self.interval = interval
        self.away_entity = away_entity
        self.away_states = away_states
        self.rooms = rooms


def parse_config(conf: Dict[str, Any]) -> Runtime:
    """Prüft die Einstellung und baut daraus die Räume. Wirft ValueError bei Fehlern."""
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    settings = Settings(
        away_temp=float(conf.get("away_temp", 17)),
        frost_temp=float(conf.get("frost_temp", 5)),
        window_delay_s=int(conf.get("window_delay", 60)),
    )
    interval = int(conf.get("interval", 30))
    if not 5 <= interval <= 600:
        raise ValueError("interval muss zwischen 5 und 600 Sekunden liegen")
    away = conf.get("away") or {}
    away_entity = away.get("entity")
    away_states = [str(s) for s in away.get("states", ["armed_away"])]

    rooms_conf = conf.get("rooms")
    if not rooms_conf:
        raise ValueError("rooms fehlt")
    rooms: List[Room] = []
    for r in rooms_conf:
        name = str(r["name"])
        climate = str(r["climate"])
        if not climate.startswith("climate."):
            raise ValueError(f"{name}: climate muss ein climate.-Eintrag sein")
        windows = [str(w) for w in r.get("windows", [])]
        blocks = build_blocks(r["schedule"])
        if not blocks:
            raise ValueError(f"{name}: schedule ist leer")
        for b in blocks:
            for d in b.days:
                if d not in WEEKDAYS:
                    raise ValueError(f"{name}: unbekannter Tag {d}")
            if not 5 <= b.temp <= 30:
                raise ValueError(f"{name}: Temperatur {b.temp} außerhalb 5 bis 30")
        away_temp = float(r["away_temp"]) if "away_temp" in r else None
        rooms.append(Room(name, climate, windows, blocks, RoomController(settings, away_temp)))
    return Runtime(interval, away_entity, away_states, rooms)


async def run_tick(hass, rt: Runtime, now) -> Dict[str, Any]:
    """Ein Durchlauf. now = aktuelle Ortszeit (mit Zeitzone)."""
    away = False
    if rt.away_entity:
        st = hass.states.get(rt.away_entity)
        away = bool(st and st.state in rt.away_states)

    report: Dict[str, Any] = {}
    for room in rt.rooms:
        st = hass.states.get(room.climate)
        hvac = st.state if st else "unavailable"
        target = None
        if st is not None:
            t = st.attributes.get("temperature")
            target = float(t) if isinstance(t, (int, float)) else None
        any_open = any((hass.states.get(w) is not None and hass.states.get(w).state == "on") for w in room.windows)
        decision = room.controller.decide(now, room.blocks, target, hvac, away, any_open)
        if decision.target is not None:
            try:
                await hass.services.async_call(
                    "climate", "set_temperature",
                    {"entity_id": room.climate, "temperature": decision.target}, blocking=True)
            except Exception as err:  # noqa: BLE001 - ein Raum darf die anderen nicht stoppen
                _LOGGER.warning("%s: Temperatur setzen fehlgeschlagen: %s", room.name, err)
                decision = type(decision)(None, "fehler", decision.desired)
        report[room.name] = {"soll": decision.desired, "gesendet": decision.target, "grund": decision.reason}
    hass.states.async_set(STATUS_ENTITY, "ok", {"friendly_name": "Homeward Heizung", "abwesend": away, "raeume": report})
    return report


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (KeyError, ValueError, TypeError) as err:
        _LOGGER.error("Homeward Heizung: Einstellung fehlerhaft: %s", err)
        return False

    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.util import dt as dt_util

    async def _tick(_now=None):
        try:
            await run_tick(hass, rt, dt_util.now())
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Homeward Heizung: Durchlauf fehlgeschlagen")

    async_track_time_interval(hass, _tick, timedelta(seconds=rt.interval))
    hass.async_create_task(_tick())
    _LOGGER.info("Homeward Heizung gestartet: %d Räume", len(rt.rooms))
    return True
