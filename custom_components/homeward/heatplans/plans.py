"""Heizpläne je Bereich (reine Logik).

Jeder Bereich (Wohnen, Schlafen, Büro, Gänge ...) hat eigene Pläne und wird einzeln dazugeschaltet.
Ein Plan kann auf einem anderen aufbauen (based_on): dann steht nur das drin, was anders ist.
Eine Kombination schaltet mehrere Bereiche auf einmal.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

OFF = "aus"
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DAYS = ("werktag", "wochenende")


def _points(raw) -> List[Tuple[int, float]]:
    out = []
    for item in raw:
        t, temp = str(item[0]), float(item[1])
        if not _TIME.match(t):
            raise ValueError("Uhrzeit bitte als HH:MM: " + t)
        if not 5 <= temp <= 30:
            raise ValueError("Temperatur muss zwischen 5 und 30 liegen")
        out.append((int(t[:2]) * 60 + int(t[3:]), temp))
    if not out:
        raise ValueError("Plan ohne Zeiten")
    return sorted(out)


def _room(raw) -> Dict[str, List[Tuple[int, float]]]:
    """Eine Liste gilt jeden Tag; sonst getrennt nach werktag und wochenende."""
    if isinstance(raw, dict):
        if set(raw) != set(DAYS):
            raise ValueError("Bitte werktag und wochenende angeben")
        return {d: _points(raw[d]) for d in DAYS}
    pts = _points(raw)
    return {d: pts for d in DAYS}


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict) or not conf.get("areas"):
        raise ValueError("areas fehlt")
    areas = {}
    for key, area in conf["areas"].items():
        rooms = dict(area.get("rooms") or {})
        if not rooms or any(not str(e).startswith("climate.") for e in rooms.values()):
            raise ValueError("%s: rooms braucht je Zimmer eine climate-Einheit" % key)
        raw = area.get("plans") or {}
        plans: Dict[str, Dict[str, Any]] = {}

        def build(name, seen=()):
            if name in plans:
                return plans[name]
            if name not in raw or name in seen:
                raise ValueError("%s: Plan '%s' fehlt oder baut im Kreis auf sich selbst auf" % (key, name))
            entry = dict(raw[name] or {})
            base = entry.pop("based_on", None)
            out = dict(build(base, seen + (name,))) if base else {}
            every = entry.pop("alle", None)
            if every is not None:
                out.update({r: _room(every) for r in rooms})
            for room, value in entry.items():
                if room not in rooms:
                    raise ValueError("%s: unbekanntes Zimmer '%s' im Plan '%s'" % (key, room, name))
                out[room] = _room(value)
            plans[name] = out
            return out

        for name in raw:
            if name == OFF:
                raise ValueError("'aus' ist reserviert")
            build(name)
        if not plans:
            raise ValueError("%s: keine Pläne" % key)
        areas[key] = {"rooms": rooms, "plans": plans}
    combos = {}
    for name, pick in (conf.get("combinations") or {}).items():
        for a, p in pick.items():
            if a not in areas or (p != OFF and p not in areas[a]["plans"]):
                raise ValueError("Kombination %s: %s/%s gibt es nicht" % (name, a, p))
        combos[name] = dict(pick)
    return {"areas": areas, "combinations": combos}


def temperature_at(points: List[Tuple[int, float]], minute: int) -> float:
    """Letzter Zeitpunkt bis jetzt; vor dem ersten gilt der letzte vom Vortag."""
    past = [t for m, t in points if m <= minute]
    return past[-1] if past else points[-1][1]


class Scheduler:
    def __init__(self, rt: Dict[str, Any], selection: Optional[Dict[str, str]] = None):
        self.rt = rt
        self.selection = {a: OFF for a in rt["areas"]}
        for a, p in (selection or {}).items():
            if a in self.selection and (p == OFF or p in rt["areas"][a]["plans"]):
                self.selection[a] = p
        self.applied: Dict[str, float] = {}

    def select(self, area: str, plan: str) -> None:
        if area not in self.selection or (plan != OFF and plan not in self.rt["areas"][area]["plans"]):
            raise ValueError("Bereich oder Plan unbekannt: %s / %s" % (area, plan))
        self.selection[area] = plan
        for entity in self.rt["areas"][area]["rooms"].values():
            self.applied.pop(entity, None)       # neu setzen

    def combine(self, name: str) -> None:
        if name not in self.rt["combinations"]:
            raise ValueError("Kombination unbekannt: " + str(name))
        for a, p in self.rt["combinations"][name].items():
            self.select(a, p)

    def due(self, minute: int, weekend: bool) -> Dict[str, float]:
        """Nur was sich seit dem letzten Mal geändert hat: Handverstellungen bleiben bis zur nächsten Zeit."""
        out = {}
        day = DAYS[1] if weekend else DAYS[0]
        for key, area in self.rt["areas"].items():
            plan = self.selection[key]
            if plan == OFF:
                continue
            for room, pts in area["plans"][plan].items():
                entity, temp = area["rooms"][room], temperature_at(pts[day], minute)
                if self.applied.get(entity) != temp:
                    out[entity] = temp
        return out
