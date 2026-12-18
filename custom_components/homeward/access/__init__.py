"""Homeward Zugänge: Gäste-Code für UniFi Access, z. B. für ein Gartenfest.

Einstellung (je Wohnung im eigenen Home Assistant):
  homeward:
    access:
      host: 192.168.1.1
      token: !secret unifi_access_token
      owner: Wohnung 1
      doors: [Gartentor, Balkontür]     # nur diese darf die Wohnung vergeben
      max_hours: 24
      see_all: true                     # alle Personen aus UniFi abgleichen (sonst nur selbst angelegte)
Aktionen: homeward_access.create_guest (Antwort enthält den Code), .list_guests, .revoke_guest
Die Trennung der Wohnungen sitzt hier im Home Assistant. Der Schlüssel der Konsole bleibt hier.
Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from .guests import AccessError, Guests
from .people import People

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
            "max_hours": float(conf.get("max_hours", 24)), "verify_ssl": bool(conf.get("verify_ssl", False)), "see_all": bool(conf.get("see_all", False))}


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

    guests = People(request, rt["owner"], rt["doors"], rt["max_hours"])
    guests.see_all = rt["see_all"]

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

    async def list_doors(call):
        return {"doors": rt["doors"]}

    async def revoke_guest(call):
        await guarded(guests.revoke(call.data.get("id")))

    def door_list(value):
        return value.split(",") if isinstance(value, str) else (value or [])

    async def create_person(call):
        return await guarded(guests.create_person(call.data.get("first_name"), call.data.get("last_name"),
                                                  door_list(call.data.get("doors"))))

    async def update_person(call):
        await guarded(guests.update_person(call.data.get("id"), call.data.get("first_name"), call.data.get("last_name"),
                                           door_list(call.data.get("doors"))))

    async def list_persons(call):
        return {"persons": await guarded(guests.with_doors())}

    async def set_doors(call):
        await guarded(guests.set_doors(call.data.get("id"), door_list(call.data.get("doors"))))

    async def set_pin(call):
        return {"pin": await guarded(guests.set_pin(call.data.get("id")))}

    async def start_card(call):
        return {"session_id": await guarded(guests.start_card(call.data.get("id"), call.data.get("reader_id")))}

    async def finish_card(call):
        await guarded(guests.finish_card(call.data.get("id"), call.data.get("session_id")))

    async def invite_phone(call):
        await guarded(guests.invite_phone(call.data.get("id"), call.data.get("email")))

    async def remove_person(call):
        await guarded(guests.remove_person(call.data.get("id")))

    async def history(call):
        return {"entries": await guarded(guests.history(call.data.get("days", 7)))}

    for name, func in (("create_person", create_person), ("list_persons", list_persons), ("set_pin", set_pin),
                       ("start_card", start_card), ("history", history)):
        hass.services.async_register(DOMAIN, name, func, supports_response=SupportsResponse.ONLY)
    for name, func in (("update_person", update_person), ("set_doors", set_doors), ("finish_card", finish_card), ("invite_phone", invite_phone), ("remove_person", remove_person)):
        hass.services.async_register(DOMAIN, name, func)
    hass.services.async_register(DOMAIN, "create_guest", create_guest, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "list_guests", list_guests, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "revoke_guest", revoke_guest)
    hass.services.async_register(DOMAIN, "list_doors", list_doors, supports_response=SupportsResponse.ONLY)
    return True
