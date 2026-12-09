"""Zugang zur offiziellen UniFi-Protect-Schnittstelle (Integration API, API-Schlüssel)."""

from __future__ import annotations

from typing import Dict, List

from .talk import CAMERAS_PATH, TALKBACK_PATH, TalkbackSession, find_camera_id, parse_session


class ProtectClient:
    """http: ein aiohttp.ClientSession (in Home Assistant fest enthalten) oder ein Test-Ersatz."""

    def __init__(self, http, host: str, api_key: str, verify_ssl: bool = False):
        if not host or not api_key:
            raise ValueError("UniFi-Adresse und API-Schlüssel nötig")
        self.http = http
        self.base = host if host.startswith("http") else f"https://{host}"
        self.base = self.base.rstrip("/")
        self.headers = {"X-API-KEY": api_key, "Accept": "application/json"}
        self.ssl = None if verify_ssl else False
        self._ids: Dict[str, str] = {}

    async def _req(self, method: str, path: str):
        async with self.http.request(method, self.base + path, headers=self.headers, ssl=self.ssl) as r:
            if r.status >= 400:
                raise RuntimeError(f"UniFi antwortet {r.status} auf {path}")
            return await r.json()

    async def cameras(self) -> List[Dict]:
        data = await self._req("GET", CAMERAS_PATH)
        return data if isinstance(data, list) else data.get("data", [])

    async def camera_id(self, name_or_id: str) -> str:
        if name_or_id in self._ids:
            return self._ids[name_or_id]
        cid = find_camera_id(await self.cameras(), name_or_id)
        if not cid:
            raise RuntimeError(f"Kamera '{name_or_id}' in UniFi Protect nicht gefunden")
        self._ids[name_or_id] = cid
        return cid

    async def talkback(self, name_or_id: str) -> TalkbackSession:
        cid = await self.camera_id(name_or_id)
        return parse_session(await self._req("POST", TALKBACK_PATH.format(camera_id=cid)))
