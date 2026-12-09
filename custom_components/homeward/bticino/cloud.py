"""Homeward BTicino: Anbindung von BTicino Classe 100X/300X über die Netatmo-Cloud (ohne Home Assistant testbar).

Wichtig:
- Keine offizielle Schnittstelle für Türsprechanlagen. Der Weg folgt öffentlich dokumentierten
  Beobachtungen (Projekt pybticino). Homeward liefert KEINE fremden App-Zugangsdaten mit:
  client_id und client_secret werden in der Einstellung eingetragen.
- Das Sprechen drinnen <-> draußen läuft immer lokal über das BTicino-Kabel und braucht das hier nicht.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

BASE_URL = "https://app.netatmo.net"
TOKEN_PATH = "/oauth2/token"
HOMESDATA_PATH = "/api/homesdata"
SETSTATE_PATH = "/syncapi/v1/setstate"
PUSH_WS_URL = "wss://app-ws.netatmo.net/ws/"
APP_TYPE = "app_camera"

# Modularten laut Beobachtung: BNEU = Außenstation, BNDL = Türschloss, BNSL = Treppenlicht
EXTERNAL_UNIT, DOOR_LOCK, STAIR_LIGHT = "BNEU", "BNDL", "BNSL"


@dataclass
class Token:
    access: str = ""
    refresh: str = ""
    expires_at: float = 0.0

    def valid(self, now: Optional[float] = None) -> bool:
        return bool(self.access) and (now if now is not None else time.time()) < self.expires_at - 60


@dataclass
class Module:
    id: str
    name: str
    type: str
    bridge: str = ""


@dataclass
class Home:
    id: str
    name: str
    modules: List[Module] = field(default_factory=list)

    def by_type(self, t: str) -> List[Module]:
        return [m for m in self.modules if m.type == t]

    def find(self, name_or_id: str, t: Optional[str] = None) -> Optional[Module]:
        low = name_or_id.strip().lower()
        for m in self.modules:
            if (t is None or m.type == t) and (m.id == name_or_id or m.name.strip().lower() == low):
                return m
        return None


def token_form(conf: Dict[str, Any], token: Optional[Token]) -> Dict[str, str]:
    """Formular für die Anmeldung: mit Refresh-Token, sonst mit Benutzer und Passwort."""
    base = {"client_id": conf["client_id"], "client_secret": conf["client_secret"]}
    if token and token.refresh:
        return {**base, "grant_type": "refresh_token", "refresh_token": token.refresh}
    return {**base, "grant_type": "password", "username": conf["username"], "password": conf["password"],
            "scope": "security_scopes", "app_version": conf.get("app_version", "4.1.1.3")}


def parse_token(data: Dict[str, Any], now: Optional[float] = None) -> Token:
    if not data.get("access_token"):
        raise ValueError("Anmeldung bei Netatmo fehlgeschlagen")
    return Token(access=data["access_token"], refresh=data.get("refresh_token", ""),
                 expires_at=(now if now is not None else time.time()) + float(data.get("expires_in", 10800)))


def homesdata_body() -> Dict[str, Any]:
    return {"app_type": APP_TYPE, "sync_measurements": False}


def parse_homes(data: Dict[str, Any]) -> List[Home]:
    homes = []
    for h in (data.get("body") or {}).get("homes", []):
        mods = [Module(id=str(m.get("id")), name=str(m.get("name", m.get("id"))), type=str(m.get("type", "")),
                       bridge=str(m.get("bridge", ""))) for m in h.get("modules", [])]
        homes.append(Home(id=str(h.get("id")), name=str(h.get("name", "")), modules=mods))
    return homes


def setstate_body(home: Home, module: Module, state: Dict[str, Any], timezone: str = "Europe/Rome") -> Dict[str, Any]:
    m: Dict[str, Any] = {"id": module.id, **state}
    if module.bridge and module.bridge != module.id:
        m["bridge"] = module.bridge
    return {"app_type": APP_TYPE, "home": {"id": home.id, "timezone": timezone, "modules": [m]}}


def subscribe_message(token: Token, app_version: str = "4.1.1.3") -> str:
    return json.dumps({"action": "Subscribe", "access_token": token.access, "app_type": APP_TYPE,
                       "platform": "Android", "version": app_version})


@dataclass
class Call:
    session_id: str
    home_id: str
    unit_id: Optional[str]
    snapshot_url: Optional[str]


def parse_push(raw: str) -> Optional[Call]:
    """Erkennt ein Klingeln in einer Push-Nachricht. Gleiche session_id kommt mehrfach: der Aufrufer filtert."""
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(msg, dict):
        return None
    pt = str(msg.get("push_type", ""))
    ex = msg.get("extra_params") or {}
    if pt.endswith("-incoming_call") or ex.get("event_type") == "incoming_call":
        return Call(session_id=str(ex.get("session_id", "")), home_id=str(ex.get("home_id", "")),
                    unit_id=None, snapshot_url=ex.get("snapshot_url"))
    if pt.endswith("-rtc"):
        sd = ((ex.get("data") or {}).get("session_description") or {})
        if (ex.get("data") or {}).get("type") == "offer":
            return Call(session_id=str(ex.get("session_id", "")), home_id=str(ex.get("home_id", "")),
                        unit_id=sd.get("module_id"), snapshot_url=None)
    return None


class CallDedup:
    """Dieselbe Klingel kommt über mehrere Nachrichten; nur einmal melden, Kamera-ID nachtragen."""

    def __init__(self, keep_s: float = 60):
        self.keep = keep_s
        self.seen: Dict[str, float] = {}

    def first(self, call: Call, now: Optional[float] = None) -> bool:
        now = now if now is not None else time.time()
        for k in [k for k, t in self.seen.items() if now - t > self.keep]:
            del self.seen[k]
        if not call.session_id or call.session_id in self.seen:
            return False
        self.seen[call.session_id] = now
        return True
