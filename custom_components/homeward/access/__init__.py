"""Homeward Zugänge: Gäste-Code für UniFi Access, z. B. für ein Gartenfest.

Einstellung (je Wohnung im eigenen Home Assistant):
  homeward:
    access:
      host: 192.168.1.1
      token: !secret unifi_access_token
      owner: Wohnung 1
      doors: [Gartentor, Balkontür]     # nur diese darf die Wohnung vergeben
      max_hours: 24
Aktionen: homeward_access.create_guest (Antwort enthält den Code), .list_guests, .revoke_guest
Die Trennung der Wohnungen sitzt hier im Home Assistant. Der Schlüssel der Konsole bleibt hier.
Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from .guests import AccessError, Guests

DOMAIN = "homeward_access"
_LOGGER = logging.getLogger(__name__)


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    for key in ("host", "token", "owner", "doors"):
        if not conf.get(key):
            raise ValueError(key + " fehlt")
    host = str(conf["host"])
    if any(c in host for c in "/?#@ "):
        raise ValueError("host ist nur die Adresse der Konsole, ohne https:// und Pfad")
    return {"host": host, "token": str(conf["token"]), "owner": str(conf["owner"]), "doors": list(conf["doors"]),
            "max_hours": float(conf.get("max_hours", 24)), "verify_ssl": bool(conf.get("verify_ssl", False))}


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (ValueError, TypeError) as err:
        _LOGGER.error("Homeward Zugänge: Einstellung fehlerhaft: %s", err)
        return False

    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    session = async_get_clientsession(hass, verify_ssl=rt["verify_ssl"])

    async def request(method: str, path: str, body):
        async with session.request(method, "https://%s:12445%s" % (rt["host"], path), json=body, timeout=15,
                                   headers={"Authorization": "Bearer " + rt["token"]}) as res:
            data = await res.json(content_type=None)
        if res.status >= 300 or (data or {}).get("code") != "SUCCESS":
            raise AccessError("UniFi Access lehnt ab (%s)" % ((data or {}).get("code") or res.status))
        return data.get("data")

    guests = Guests(request, rt["owner"], rt["doors"], rt["max_hours"])

    async def guarded(coro):
        try:
            return await coro
        except AccessError as err:
            raise HomeAssistantError(str(err)) from err

    async def create_guest(call):
        doors = call.data.get("doors") or []
        if isinstance(doors, str):
            doors = doors.split(",")
        return await guarded(guests.create(call.data.get("name"), doors, call.data.get("hours", 6), call.data.get("start")))

    async def list_guests(call):
        return {"guests": await guarded(guests.list())}

    async def revoke_guest(call):
        await guarded(guests.revoke(call.data.get("id")))

    hass.services.async_register(DOMAIN, "create_guest", create_guest, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "list_guests", list_guests, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "revoke_guest", revoke_guest)
    return True
