"""Gäste-Codes für UniFi Access: nur die eigenen Türen, nur für begrenzte Zeit (reine Logik).

Nutzt die offizielle UniFi-Access-Schnittstelle (Port 12445). Nicht an einer echten Anlage getestet.
"""

from __future__ import annotations

import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

BASE = "/api/v1/developer"
_ID = re.compile(r"^[0-9a-fA-F-]{8,64}$")


class AccessError(Exception):
    pass


Request = Callable[[str, str, Optional[Dict[str, Any]]], Awaitable[Any]]


class Guests:
    def __init__(self, request: Request, owner: str, allowed_doors: List[str], max_hours: float = 24,
                 clock: Callable[[], float] = time.time):
        if not allowed_doors:
            raise AccessError("Keine erlaubten Türen eingetragen")
        if not re.fullmatch(r"[\wÄÖÜäöüß .-]{1,40}", owner or ""):
            raise AccessError("owner fehlt oder enthält unerlaubte Zeichen")
        self.request, self.owner, self.max_hours, self.clock = request, owner, float(max_hours), clock
        self.allowed = [d.strip().lower() for d in allowed_doors]

    @property
    def marker(self) -> str:
        return "homeward:" + self.owner

    async def doors(self) -> Dict[str, str]:
        """Name -> ID, nur die Türen dieser Wohnung."""
        out = {}
        for d in await self.request("GET", BASE + "/doors", None) or []:
            name, did = str(d.get("name") or ""), str(d.get("id") or "")
            if name.lower() in self.allowed and _ID.match(did):
                out[name] = did
        return out

    async def create(self, name: str, doors: List[str], hours: float, start: Optional[float] = None) -> Dict[str, Any]:
        name = " ".join(str(name or "").split())[:40]
        if not name:
            raise AccessError("Name des Gastes fehlt")
        if not 0 < float(hours) <= self.max_hours:
            raise AccessError("Dauer muss zwischen 0 und %g Stunden liegen" % self.max_hours)
        have = {k.lower(): (k, v) for k, v in (await self.doors()).items()}
        wanted = [str(d).strip().lower() for d in doors if str(d).strip()]
        if not wanted:
            raise AccessError("Keine Tür gewählt")
        bad = [d for d in wanted if d not in have]
        if bad:
            raise AccessError("Diese Tür gehört nicht zu eurer Wohnung oder gibt es nicht: " + ", ".join(bad))
        now = self.clock()
        begin = max(now, float(start)) if start else now
        end = begin + float(hours) * 3600
        visitor = await self.request("POST", BASE + "/visitors", {
            "first_name": name, "last_name": "Gast", "remarks": self.marker, "visit_reason": "Others",
            "start_time": int(begin), "end_time": int(end),
            "resources": [{"id": have[d][1], "type": "door"} for d in wanted]})
        vid = str((visitor or {}).get("id") or "")
        if not _ID.match(vid):
            raise AccessError("UniFi hat keinen Gast angelegt")
        try:
            pin = str(await self.request("POST", BASE + "/credentials/pin_codes", {}) or "")
            if not pin.isdigit():
                raise AccessError("UniFi hat keinen Code geliefert")
            await self.request("PUT", BASE + "/visitors/%s/pin_codes" % vid, {"pin_code": pin})
        except Exception:
            await self.request("DELETE", BASE + "/visitors/%s?is_force=true" % vid, None)
            raise
        return {"id": vid, "pin": pin, "start": int(begin), "end": int(end), "doors": [have[d][0] for d in wanted]}

    async def list(self) -> List[Dict[str, Any]]:
        """Nur die Gäste, die diese Wohnung selbst angelegt hat (ohne Codes)."""
        rows = await self.request("GET", BASE + "/visitors?page_size=200", None) or []
        return [{"id": v.get("id"), "name": v.get("first_name"), "end": v.get("end_time"), "status": v.get("status")}
                for v in rows if v.get("remarks") == self.marker]

    async def revoke(self, visitor_id: str) -> None:
        if not _ID.match(str(visitor_id or "")) or visitor_id not in {g["id"] for g in await self.list()}:
            raise AccessError("Diesen Gast gibt es nicht oder er gehört einer anderen Wohnung")
        await self.request("DELETE", BASE + "/visitors/%s?is_force=true" % visitor_id, None)
