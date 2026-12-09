"""Homeward Sprechen: Gegensprechen mit der Tür in Apple Home und Homey.

- Apple Home: je Eintrag eine eigene Video-Türklingel (Bild, Ton, Taste "Sprechen", Klingel).
  Wird einmal in der Home-App hinzugefügt; den Code zeigt Home Assistant als Meldung an.
- Homey (und jede Webseite): Sprech-Zugang über Websocket
  /api/homeward_intercom/talk/<key>?secret=<talk_secret>, Ton: PCM 16 Bit, mono, 16 kHz.
- Ton zur Tür: offizielle UniFi-Protect-Schnittstelle (Talkback), ffmpeg aus Home Assistant.
Einstellung: siehe homeward_sprechen.yaml im Ordner "packages". Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
from typing import Any, Dict, List

from .protect import ProtectClient
from .talk import pcm_to_door_cmd

DOMAIN = "homeward_intercom"
_LOGGER = logging.getLogger(__name__)


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    u = conf.get("unifi") or {}
    if not u.get("host") or not u.get("api_key"):
        raise ValueError("unifi.host und unifi.api_key nötig")
    secret = str(conf.get("talk_secret") or "")
    if len(secret) < 16:
        raise ValueError("talk_secret muss mindestens 16 Zeichen lang sein")
    doors = []
    ports = set()
    for d in conf.get("doors", []):
        port = int(d.get("homekit_port", 21080 + len(doors)))
        if port in ports:
            raise ValueError(f"homekit_port {port} doppelt")
        ports.add(port)
        doors.append({"key": str(d["key"]), "name": str(d["name"]), "camera": str(d["camera"]),
                      "protect_camera": str(d.get("protect_camera") or d["name"]),
                      "bell": d.get("bell"), "unlock": d.get("unlock"), "homekit_port": port, "homekit": bool(d.get("homekit", True))})
    if not doors:
        raise ValueError("mindestens eine Tür nötig")
    keys = [d["key"] for d in doors]
    if len(set(keys)) != len(keys):
        raise ValueError("key der Türen muss eindeutig sein")
    return {"unifi": u, "secret": secret, "doors": doors}


def secret_ok(rt: Dict[str, Any], given: str) -> bool:
    return hmac.compare_digest(str(given or ""), rt["secret"])


def given_secret(request) -> str:
    """Bevorzugt im Kopf "X-Homeward-Secret" (landet in keinem Protokoll); als Ersatz ?secret= (nur für Browser)."""
    return request.headers.get("X-Homeward-Secret") or request.query.get("secret") or ""


class PcmBridge:
    """Nimmt Ton-Stücke (PCM) an und schiebt sie in ffmpeg, das sie zur Tür schickt."""

    def __init__(self, ffmpeg: str, protect: ProtectClient, protect_camera: str, spawn=None):
        self.ffmpeg = ffmpeg
        self.protect = protect
        self.protect_camera = protect_camera
        self.spawn = spawn or (lambda *cmd: asyncio.create_subprocess_exec(
            *cmd, stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL))
        self.proc = None

    async def start(self) -> None:
        ts = await self.protect.talkback(self.protect_camera)
        self.proc = await self.spawn(*pcm_to_door_cmd(self.ffmpeg, ts))

    async def feed(self, chunk: bytes) -> None:
        if self.proc is None or not chunk:
            return
        self.proc.stdin.write(chunk)
        await self.proc.stdin.drain()

    async def stop(self) -> None:
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
            await asyncio.wait_for(self.proc.wait(), 3)
        except Exception:  # noqa: BLE001
            try:
                self.proc.kill()
            except Exception:  # noqa: BLE001
                pass
        self.proc = None


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (KeyError, ValueError, TypeError) as err:
        _LOGGER.error("Homeward Sprechen: Einstellung fehlerhaft: %s", err)
        return False

    from aiohttp import web
    from homeassistant.components.http import HomeAssistantView
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    from homeassistant.components.ffmpeg import get_ffmpeg_manager

    ffmpeg = get_ffmpeg_manager(hass).binary
    protect = ProtectClient(async_get_clientsession(hass, verify_ssl=False), rt["unifi"]["host"],
                            rt["unifi"]["api_key"], bool(rt["unifi"].get("verify_ssl", False)))
    doors = {d["key"]: d for d in rt["doors"]}

    class DoorsView(HomeAssistantView):
        url = "/api/homeward_intercom/doors"
        name = "api:homeward_intercom:doors"
        requires_auth = False

        async def get(self, request):
            if not secret_ok(rt, given_secret(request)):
                return web.Response(status=401)
            return self.json([{"key": d["key"], "name": d["name"], "camera": d["camera"], "unlock": d.get("unlock")} for d in rt["doors"]])

    class TalkView(HomeAssistantView):
        url = "/api/homeward_intercom/talk/{key}"
        name = "api:homeward_intercom:talk"
        requires_auth = False

        async def get(self, request, key):
            if not secret_ok(rt, given_secret(request)) or key not in doors:
                return web.Response(status=401)
            ws = web.WebSocketResponse(heartbeat=20)
            await ws.prepare(request)
            bridge = PcmBridge(ffmpeg, protect, doors[key]["protect_camera"])
            try:
                await bridge.start()
                await ws.send_str("bereit")
                async for msg in ws:
                    if msg.type == web.WSMsgType.BINARY:
                        await bridge.feed(msg.data)
                    elif msg.type in (web.WSMsgType.CLOSE, web.WSMsgType.ERROR):
                        break
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Homeward Sprechen: %s", err)
                if not ws.closed:
                    await ws.send_str(f"fehler: {err}")
            finally:
                await bridge.stop()
                if not ws.closed:
                    await ws.close()
            return ws

    hass.http.register_view(DoorsView())
    hass.http.register_view(TalkView())

    hk = [d for d in rt["doors"] if d["homekit"]]
    if hk:
        hass.async_create_task(_start_homekit(hass, rt, hk, ffmpeg, protect))
    return True


async def _start_homekit(hass, rt, doors: List[Dict], ffmpeg: str, protect: ProtectClient) -> None:
    try:
        from pyhap.accessory_driver import AccessoryDriver
        from homeassistant.components import camera as cam
        from homeassistant.components import persistent_notification, zeroconf
        from homeassistant.components.network import async_get_source_ip
        from homeassistant.helpers.event import async_track_state_change_event
        from .homekit import build_accessory_class, camera_options
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("Homeward Sprechen: Apple-Home-Teil nicht verfügbar: %s", err)
        return
    Cls = build_accessory_class()
    ip = await async_get_source_ip(hass)
    zc = await zeroconf.async_get_async_instance(hass)
    for d in doors:
        try:
            driver = AccessoryDriver(port=d["homekit_port"], address=ip, loop=hass.loop, async_zeroconf_instance=zc,
                                     persist_file=hass.config.path(f".storage/homeward_intercom.{d['key']}.state"))

            async def source(eid=d["camera"]):
                return await cam.async_get_stream_source(hass, eid)

            async def snapshot(width, eid=d["camera"]):
                img = await cam.async_get_image(hass, eid, width=width)
                return img.content

            async def talkback(pc=d["protect_camera"]):
                return await protect.talkback(pc)

            acc = Cls(camera_options(ip), driver, d["name"], ffmpeg, source, talkback, snapshot)
            driver.add_accessory(acc)
            await driver.async_start()
            if d.get("bell"):
                async def _ring(event, a=acc):
                    new, old = event.data.get("new_state"), event.data.get("old_state")
                    if new is not None and new.state == "on" and (old is None or old.state != "on"):
                        a.ring()
                async_track_state_change_event(hass, [d["bell"]], _ring)
            if not driver.state.paired_clients:
                persistent_notification.async_create(hass,
                    f"In der Home-App: Gerät hinzufügen > Weitere Optionen > „{d['name']}“, Code "
                    f"{driver.state.pincode.decode()}", title="Homeward Sprechen", notification_id=f"homeward_intercom_{d['key']}")
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("Homeward Sprechen: Tür %s nicht gestartet: %s", d["key"], err)


