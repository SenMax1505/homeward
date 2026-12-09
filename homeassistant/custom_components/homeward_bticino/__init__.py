"""Homeward BTicino: Klingeln, Bild beim Klingeln, Tür öffnen und Treppenlicht der BTicino Classe 100X/300X.

Läuft über die Netatmo-Cloud. Das Sprechen drinnen <-> draußen bleibt lokal auf dem BTicino-Kabel.
- Klingel-Sensor: binary_sensor.homeward_bticino_klingel (kurz "on" bei jedem Klingeln),
  Bild-Adresse als Merkmal "snapshot_url". Diesen Sensor bei "Homeward Klingel" als bell eintragen.
- Aktion homeward_bticino.unlock (door: Name oder ID des Türschlosses) und homeward_bticino.stair_light.
Einstellung: siehe homeward_bticino.yaml im Ordner "packages". Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from .cloud import (BASE_URL, DOOR_LOCK, HOMESDATA_PATH, PUSH_WS_URL, SETSTATE_PATH, STAIR_LIGHT, TOKEN_PATH,
                    CallDedup, Home, Token, homesdata_body, parse_homes, parse_push, parse_token,
                    setstate_body, subscribe_message, token_form)

DOMAIN = "homeward_bticino"
SENSOR = "binary_sensor.homeward_bticino_klingel"
_LOGGER = logging.getLogger(__name__)


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    for k in ("username", "password", "client_id", "client_secret"):
        if not conf.get(k):
            raise ValueError(f"{k} fehlt")
    return dict(conf)


class BticinoCloud:
    """Kleiner Netatmo-Client. http: aiohttp.ClientSession (in Home Assistant enthalten) oder Test-Ersatz."""

    def __init__(self, http, conf: Dict[str, Any], base: str = BASE_URL):
        self.http, self.conf, self.base = http, conf, base
        self.token: Optional[Token] = None
        self.home: Optional[Home] = None

    async def _token(self) -> Token:
        if self.token and self.token.valid():
            return self.token
        try:
            async with self.http.post(self.base + TOKEN_PATH, data=token_form(self.conf, self.token)) as r:
                data = await r.json()
                if r.status >= 400:
                    raise ValueError(str(data))
        except Exception:  # noqa: BLE001
            if self.token and self.token.refresh:     # Refresh fehlgeschlagen: neu anmelden
                self.token = None
                return await self._token()
            raise
        self.token = parse_token(data)
        return self.token

    async def _post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        t = await self._token()
        async with self.http.post(self.base + path, json=body,
                                  headers={"Authorization": "Bearer " + t.access}) as r:
            data = await r.json()
            if r.status >= 400:
                raise RuntimeError(f"Netatmo antwortet {r.status}")
            return data

    async def load_home(self) -> Home:
        homes = parse_homes(await self._post(HOMESDATA_PATH, homesdata_body()))
        want = self.conf.get("home")
        home = next((h for h in homes if not want or h.name == want or h.id == want), None)
        if home is None:
            raise RuntimeError("Zuhause in Netatmo nicht gefunden")
        self.home = home
        return home

    async def set_state(self, kind: str, name_or_id: Optional[str], state: Dict[str, Any]) -> None:
        home = self.home or await self.load_home()
        mod = home.find(name_or_id, kind) if name_or_id else (home.by_type(kind) or [None])[0]
        if mod is None:
            raise RuntimeError(f"Modul '{name_or_id or kind}' nicht gefunden")
        await self._post(SETSTATE_PATH, setstate_body(home, mod, state, self.conf.get("timezone", "Europe/Rome")))

    async def unlock(self, door: Optional[str] = None) -> None:
        await self.set_state(DOOR_LOCK, door, {"lock": False})

    async def stair_light(self, name: Optional[str] = None) -> None:
        await self.set_state(STAIR_LIGHT, name, {"on": True})


async def handle_push(hass, raw: str, dedup: CallDedup, now=None) -> bool:
    """Eine Push-Nachricht verarbeiten. True, wenn ein neues Klingeln gemeldet wurde."""
    call = parse_push(raw)
    if call is None or not dedup.first(call, now):
        return False
    attrs = {"friendly_name": "BTicino Klingel", "device_class": "occupancy",
             "snapshot_url": call.snapshot_url, "unit": call.unit_id}
    hass.states.async_set(SENSOR, "on", attrs)
    await asyncio.sleep(0)
    hass.states.async_set(SENSOR, "off", attrs)
    return True


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        conf = parse_config(conf)
    except ValueError as err:
        _LOGGER.error("Homeward BTicino: Einstellung fehlerhaft: %s", err)
        return False
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    session = async_get_clientsession(hass)
    cloud = BticinoCloud(session, conf)
    dedup = CallDedup()
    hass.states.async_set(SENSOR, "off", {"friendly_name": "BTicino Klingel", "device_class": "occupancy"})

    async def _unlock(call):
        await cloud.unlock(call.data.get("door"))

    async def _light(call):
        await cloud.stair_light(call.data.get("name"))

    hass.services.async_register(DOMAIN, "unlock", _unlock)
    hass.services.async_register(DOMAIN, "stair_light", _light)

    async def _listen():
        delay = 5
        while True:
            try:
                await cloud.load_home()
                token = await cloud._token()
                async with session.ws_connect(PUSH_WS_URL, heartbeat=None) as ws:
                    await ws.send_str(subscribe_message(token))
                    delay = 5
                    async for msg in ws:
                        if msg.type.name == "TEXT":
                            await handle_push(hass, msg.data, dedup)
                        if not cloud.token or not cloud.token.valid():
                            await ws.send_str(subscribe_message(await cloud._token()))
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Homeward BTicino: Verbindung unterbrochen (%s), neuer Versuch in %s s", err, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)

    hass.async_create_background_task(_listen(), "homeward_bticino_push")
    return True
