"""Homeward Fernsehen: Sender des Netzwerk-Empfängers im Browser, am Computer und auf dem Handy.

- Senderliste: M3U vom Empfänger (z. B. SAT>IP mit Antenne und Satellit).
- Seite: /homeward_tv/?secret=<tv_secret>  (Senderliste, Suche, Bild mit Ton)
- Wiedergabe: ffmpeg aus Home Assistant macht daraus HLS (läuft auf jedem Browser und iPhone).
- Nur im Haus gedacht. Nur Adressen der eingetragenen Empfänger werden abgespielt.
Einstellung: siehe homeward_fernsehen.yaml im Ordner "packages". Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import re
import shutil
import tempfile
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from .playlist import Channel, find_channel, hls_cmd, mp4_cmd, parse_m3u

DOMAIN = "homeward_tv"
_LOGGER = logging.getLogger(__name__)
_PAGE = os.path.join(os.path.dirname(__file__), "www", "index.html")


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    secret = str(conf.get("tv_secret") or "")
    if len(secret) < 16:
        raise ValueError("tv_secret muss mindestens 16 Zeichen lang sein")
    lists = conf.get("playlists") or []
    if not lists:
        raise ValueError("mindestens eine Senderliste (playlists) nötig")
    hosts = sorted({urlparse(u).hostname for u in lists if urlparse(u).hostname})
    return {"secret": secret, "playlists": list(lists), "hosts": hosts,
            "max_streams": int(conf.get("max_streams", 2)), "copy_video": bool(conf.get("copy_video", True))}


def secret_ok(rt: Dict[str, Any], given: Optional[str]) -> bool:
    return hmac.compare_digest(str(given or ""), rt["secret"])


def _fresh_dir(path: str) -> None:
    """Leeren Ordner anlegen (Dateizugriff: nur außerhalb der Ereignisschleife aufrufen)."""
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path, exist_ok=True)


def _segment_state(folder: str, path: str):
    """(liegt im Ordner, ist schon da) - ebenfalls nur im Hintergrund aufrufen."""
    return os.path.dirname(os.path.realpath(path)) == os.path.realpath(folder), os.path.exists(path)


class StreamManager:
    """Hält höchstens max_streams Sender gleichzeitig offen; unbenutzte werden nach 60 s beendet."""

    def __init__(self, ffmpeg: str, max_streams: int, copy_video: bool, spawn=None, base_dir: Optional[str] = None):
        self.ffmpeg, self.max, self.copy_video = ffmpeg, max_streams, copy_video
        self.base = base_dir or tempfile.mkdtemp(prefix="homeward_tv_")
        self.spawn = spawn or (lambda *cmd: asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.DEVNULL,
                                                                           stderr=asyncio.subprocess.DEVNULL))
        self.running: Dict[int, Dict[str, Any]] = {}
        self._lock = asyncio.Lock()   # Start und Ende nie gleichzeitig

    def dir_for(self, number: int) -> str:
        return os.path.join(self.base, str(number))

    async def ensure(self, ch: Channel, now: Optional[float] = None) -> str:
        async with self._lock:
            return await self._ensure(ch, now)

    async def _ensure(self, ch: Channel, now: Optional[float]) -> str:
        now = now if now is not None else time.monotonic()
        cur = self.running.get(ch.number)
        if cur and cur["proc"].returncode is None:
            cur["seen"] = now
            return self.dir_for(ch.number)
        while len(self.running) >= self.max:
            oldest = min(self.running, key=lambda n: self.running[n]["seen"])
            await self._stop(oldest)
        d = self.dir_for(ch.number)
        await asyncio.to_thread(_fresh_dir, d)
        proc = await self.spawn(*hls_cmd(self.ffmpeg, ch.url, d, self.copy_video))
        self.running[ch.number] = {"proc": proc, "seen": now}
        return d

    async def stop(self, number: int) -> None:
        async with self._lock:
            await self._stop(number)

    async def _stop(self, number: int) -> None:
        cur = self.running.pop(number, None)
        if cur and cur["proc"].returncode is None:
            cur["proc"].terminate()
            try:
                await asyncio.wait_for(cur["proc"].wait(), 3)
            except Exception:  # noqa: BLE001
                cur["proc"].kill()
        await asyncio.to_thread(shutil.rmtree, self.dir_for(number), True)

    async def cleanup(self, now: Optional[float] = None, idle: float = 60) -> None:
        now = now if now is not None else time.monotonic()
        for n in [n for n, v in self.running.items() if now - v["seen"] > idle]:
            await self.stop(n)


async def load_channels(session, rt: Dict[str, Any]) -> List[Channel]:
    chans: List[Channel] = []
    for url in rt["playlists"]:
        try:
            async with session.get(url, timeout=10) as r:
                text = await r.text()
            got = parse_m3u(text, rt["hosts"])
            offset = 0 if not chans else max(c.number for c in chans)
            for c in got:
                if any(x.number == c.number for x in chans):
                    c.number += offset
            chans += got
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Homeward Fernsehen: Senderliste %s nicht lesbar: %s", url, err)
    return sorted(chans, key=lambda c: c.number)


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (KeyError, ValueError, TypeError) as err:
        _LOGGER.error("Homeward Fernsehen: Einstellung fehlerhaft: %s", err)
        return False

    from aiohttp import web
    from homeassistant.components.http import HomeAssistantView
    from homeassistant.components.ffmpeg import get_ffmpeg_manager
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    from homeassistant.helpers.event import async_track_time_interval
    from datetime import timedelta

    session = async_get_clientsession(hass)
    base_dir = await hass.async_add_executor_job(tempfile.mkdtemp, None, "homeward_tv_")
    mgr = StreamManager(get_ffmpeg_manager(hass).binary, rt["max_streams"], rt["copy_video"], base_dir=base_dir)
    state = {"channels": [], "at": 0.0}

    async def channels() -> List[Channel]:
        if not state["channels"] or time.monotonic() - state["at"] > 3600:
            state["channels"] = await load_channels(session, rt)
            state["at"] = time.monotonic()
        return state["channels"]

    def deny():
        return web.Response(status=401, text="Nicht erlaubt")

    class Page(HomeAssistantView):
        url = "/homeward_tv/"
        name = "homeward_tv:page"
        requires_auth = False

        async def get(self, request):
            if not secret_ok(rt, request.query.get("secret")):
                return deny()
            html = await hass.async_add_executor_job(lambda: open(_PAGE, encoding="utf-8").read())
            return web.Response(text=html, content_type="text/html")

    class List_(HomeAssistantView):
        url = "/api/homeward_tv/channels"
        name = "api:homeward_tv:channels"
        requires_auth = False

        async def get(self, request):
            if not secret_ok(rt, request.query.get("secret")):
                return deny()
            q = request.query.get("q")
            chans = await channels()
            if q:
                c = find_channel(chans, q)
                chans = [c] if c else []
            return self.json([{"number": c.number, "name": c.name, "group": c.group, "logo": c.logo} for c in chans])

    class Hls(HomeAssistantView):
        url = "/api/homeward_tv/hls/{number}/{file}"
        name = "api:homeward_tv:hls"
        requires_auth = False

        async def get(self, request, number, file):
            if not secret_ok(rt, request.query.get("secret")) or not number.isdigit():
                return deny()
            if not re.fullmatch(r"index(\d{1,9}\.ts|\.m3u8)", file):
                return deny()
            ch = next((c for c in await channels() if c.number == int(number)), None)
            if ch is None:
                return web.Response(status=404)
            d = await mgr.ensure(ch)
            path = os.path.join(d, file)
            inside, ready = await hass.async_add_executor_job(_segment_state, d, path)
            if not inside:
                return deny()
            for _ in range(40):                     # bis zu 10 s auf das erste Stück warten
                if ready:
                    break
                await asyncio.sleep(0.25)
                inside, ready = await hass.async_add_executor_job(_segment_state, d, path)
            if not ready:
                return web.Response(status=503, text="Sender startet noch")
            if file.endswith(".m3u8"):
                text = await hass.async_add_executor_job(lambda: open(path, encoding="utf-8").read())
                # Stück-Adressen mit dem Geheimwort versehen
                lines = [l + f"?secret={rt['secret']}" if l.endswith(".ts") else l for l in text.splitlines()]
                return web.Response(text="\n".join(lines), content_type="application/vnd.apple.mpegurl")
            return web.FileResponse(path, headers={"Content-Type": "video/mp2t"})

    mp4_active = [0]

    class Mp4(HomeAssistantView):
        url = "/api/homeward_tv/mp4/{number}"
        name = "api:homeward_tv:mp4"
        requires_auth = False

        async def get(self, request, number):
            if not secret_ok(rt, request.query.get("secret")) or not number.isdigit():
                return deny()
            ch = next((c for c in await channels() if c.number == int(number)), None)
            if ch is None:
                return web.Response(status=404)
            if mp4_active[0] >= rt["max_streams"]:
                return web.Response(status=429, text="Zu viele Streams")
            mp4_active[0] += 1
            try:
                return await self._stream(request, ch)
            finally:
                mp4_active[0] -= 1

        async def _stream(self, request, ch):
            proc = await asyncio.create_subprocess_exec(*mp4_cmd(mgr.ffmpeg, ch.url), stdin=asyncio.subprocess.DEVNULL,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            resp = web.StreamResponse(headers={"Content-Type": "video/mp4", "Cache-Control": "no-store"})
            await resp.prepare(request)
            try:
                while True:
                    chunk = await proc.stdout.read(65536)
                    if not chunk:
                        break
                    await resp.write(chunk)
            except (ConnectionResetError, asyncio.CancelledError):
                pass
            finally:
                if proc.returncode is None:
                    proc.kill()
            return resp

    for v in (Page(), List_(), Hls(), Mp4()):
        hass.http.register_view(v)
    async_track_time_interval(hass, lambda _now: hass.async_create_task(mgr.cleanup()), timedelta(seconds=30))
    return True
