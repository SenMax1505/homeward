"""Homeward Garten (freiwillige Regel): nicht gießen bei Regen oder Personen; Mähroboter bleiben daheim
bei Personen oder Bewässerung. Es wird nur gestoppt, nie von selbst gestartet.

Einstellung:
  homeward:
    garden:
      rain: [binary_sensor.wetterstation_regen]
      persons: [binary_sensor.garten_person]          # Kamera-Erkennung
      irrigation: [switch.beregnung_rasen]
      mowers: [lawn_mower.luba, lawn_mower.zweiter]
      wait_minutes: 10     # so lange nach der letzten Person noch warten
      switch: input_boolean.gartenwaechter             # freiwillig: nur wenn an
Keine Sicherheitseinrichtung; nicht an echten Geräten getestet.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List

DOMAIN = "homeward_garden"
SENSOR = "binary_sensor.homeward_garten_sperre"
_LOGGER = logging.getLogger(__name__)
_GONE = (None, "unavailable", "unknown")
_WET = ("on", "open", "opening")


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")

    def many(key):
        v = conf.get(key) or []
        return [v] if isinstance(v, str) else list(v)

    rt = {"rain": many("rain"), "persons": many("persons"), "irrigation": many("irrigation"),
          "mowers": many("mowers"), "switch": conf.get("switch"), "wait": float(conf.get("wait_minutes", 10)) * 60}
    if not rt["irrigation"] and not rt["mowers"]:
        raise ValueError("irrigation oder mowers fehlt")
    if any(not str(e).startswith("lawn_mower.") for e in rt["mowers"]):
        raise ValueError("mowers: nur lawn_mower-Einheiten")
    bad = [e for e in rt["irrigation"] if str(e).split(".")[0] not in ("switch", "valve")]
    if bad:
        raise ValueError("irrigation: nur switch oder valve: " + ", ".join(bad))
    return rt


class Garden:
    def __init__(self, rt: Dict[str, Any]):
        self.rt, self.last_person = rt, None

    async def tick(self, hass, now: float) -> List[str]:
        """Prüft alles und stoppt, was nicht laufen darf. Rückgabe: Gründe der Sperre."""
        rt = self.rt

        def state(e):
            return getattr(hass.states.get(e), "state", None)

        def publish(reasons):
            hass.states.async_set(SENSOR, "on" if reasons else "off",
                                  {"gruende": reasons, "friendly_name": "Garten-Sperre"})
            return reasons

        if rt["switch"] and state(rt["switch"]) == "off":
            return publish([])
        rain = any(state(e) == "on" for e in rt["rain"])
        seen = [state(e) for e in rt["persons"]]
        if "on" in seen:
            self.last_person = now
        person = self.last_person is not None and now - self.last_person < rt["wait"]
        blind = any(s in _GONE for s in seen)   # Kamera ausgefallen: Roboter lieber nicht fahren
        watering = any(state(e) in _WET for e in rt["irrigation"])
        reasons = [t for t, on in (("Regen", rain), ("Person im Garten", person), ("Kamera nicht erreichbar", blind),
                                   ("Bewässerung läuft", watering)) if on]
        if rain or person:
            for e in rt["irrigation"]:
                if state(e) in _WET:
                    domain = e.split(".")[0]
                    await hass.services.async_call(domain, "turn_off" if domain == "switch" else "close_valve",
                                                   {"entity_id": e}, blocking=False)
                    watering = False
        if person or blind or watering:
            for m in rt["mowers"]:
                if state(m) == "mowing":
                    await hass.services.async_call("lawn_mower", "dock", {"entity_id": m}, blocking=False)
        return publish(reasons)


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        garden = Garden(parse_config(conf))
    except (ValueError, TypeError) as err:
        _LOGGER.error("Homeward Garten: Einstellung fehlerhaft: %s", err)
        return False

    from datetime import timedelta
    from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval

    async def run(_event=None):
        await garden.tick(hass, time.monotonic())

    rt = garden.rt
    watch = rt["rain"] + rt["persons"] + rt["irrigation"] + rt["mowers"] + ([rt["switch"]] if rt["switch"] else [])
    async_track_state_change_event(hass, watch, run)
    async_track_time_interval(hass, run, timedelta(seconds=30))
    return True
