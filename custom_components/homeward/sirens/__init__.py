"""Homeward Haus-Alarm: bei Einbruch, Feuer, Kohlenmonoxid, Gas oder Sabotage gehen alle Sirenen an und Lichter blinken.

Wasser löst keine Sirene aus. Stummschalten: homeward_sirens.silence; Probealarm: homeward_sirens.test.
Zusätzlich zu Alarmanlage und Rauchmeldern, kein Ersatz dafür. Nicht an echten Geräten getestet.
"""

from __future__ import annotations

import logging

DOMAIN = "homeward_sirens"
_LOGGER = logging.getLogger(__name__)
CLASSES = ("smoke", "carbon_monoxide", "gas", "tamper")


class HouseAlarm:
    def __init__(self, conf):
        self.sirens = list(conf.get("sirens") or [])
        self.lights = list(conf.get("lights") or [])
        self.extra = list(conf.get("extra") or [])        # z. B. Alarm aus einer anderen Wohnung
        if not self.sirens and not self.lights:
            raise ValueError("sirens oder lights fehlt")
        if any(s.split(".")[0] not in ("siren", "switch") for s in self.sirens):
            raise ValueError("sirens: nur siren.* oder switch.*")
        if any(not e.startswith("light.") for e in self.lights):
            raise ValueError("lights: nur light.*")
        self.silenced = set()
        self.active = False
        self.before = {}
        self.phase = False

    def causes(self, states):
        out = set()
        for s in states:
            domain = s.entity_id.split(".")[0]
            if domain == "binary_sensor" and s.state == "on" and s.attributes.get("device_class") in CLASSES:
                out.add(s.entity_id)
            elif domain == "alarm_control_panel" and s.state == "triggered":
                out.add(s.entity_id)
            elif s.entity_id in self.extra and s.state == "on":
                out.add(s.entity_id)
        return out

    async def _call(self, hass, domain, action, entity):
        try:                                              # ein kaputtes Gerät darf die anderen nicht aufhalten
            await hass.services.async_call(domain, action, {"entity_id": entity}, blocking=False)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Haus-Alarm: %s nicht erreichbar", entity)

    async def step(self, hass, causes):
        """Einmal je Sekunde."""
        self.silenced &= causes                           # erledigte Ursachen dürfen später wieder alarmieren
        if causes - self.silenced:
            if not self.active:
                self.active = True
                self.before = {e: getattr(hass.states.get(e), "state", None) for e in self.lights}
                for s in self.sirens:
                    await self._call(hass, s.split(".")[0], "turn_on", s)
            self.phase = not self.phase
            for light in self.lights:
                await self._call(hass, "light", "turn_on" if self.phase else "turn_off", light)
        elif self.active:
            await self.stop(hass)

    async def stop(self, hass):
        self.active = self.phase = False
        for s in self.sirens:
            await self._call(hass, s.split(".")[0], "turn_off", s)
        for light, state in self.before.items():
            await self._call(hass, "light", "turn_on" if state == "on" else "turn_off", light)
        self.before = {}


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        alarm = HouseAlarm(conf)
    except (ValueError, TypeError, AttributeError) as err:
        _LOGGER.error("Homeward Haus-Alarm: Einstellung fehlerhaft: %s", err)
        return False

    from datetime import timedelta
    from homeassistant.helpers.event import async_track_time_interval

    testing = {"left": 0, "busy": False}

    async def run(_now=None):
        if testing["busy"]:
            return
        testing["busy"] = True
        try:
            causes = alarm.causes(hass.states.async_all())
            if testing["left"] > 0:
                testing["left"] -= 1
                causes.add("test")
            await alarm.step(hass, causes)
            hass.states.async_set("binary_sensor.homeward_hausalarm", "on" if alarm.active else "off",
                                  {"friendly_name": "Haus-Alarm", "causes": sorted(causes)})
        finally:
            testing["busy"] = False

    async def silence(call):
        testing["left"] = 0
        alarm.silenced = alarm.causes(hass.states.async_all())
        await alarm.stop(hass)

    async def test(call):
        testing["left"] = 5

    hass.services.async_register(DOMAIN, "silence", silence)
    hass.services.async_register(DOMAIN, "test", test)
    async_track_time_interval(hass, run, timedelta(seconds=1))
    return True
