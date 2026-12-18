"""Zeitschaltuhr (reine Logik): "für X Minuten ein" und Wochenpläne.

Jedes Einschalten merkt sich die Ausschaltzeit, damit auch nach einem Neustart sicher ausgeschaltet wird.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

DOMAINS = ("switch", "light", "fan", "valve", "input_boolean")
MAX_MINUTES = 1440
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class Clock:
    def __init__(self, devices: List[str], saved: Optional[Dict[str, Any]] = None):
        if not devices or any(str(d).split(".")[0] not in DOMAINS for d in devices):
            raise ValueError("devices: nur " + ", ".join(DOMAINS))
        self.devices = list(devices)
        saved = saved or {}
        self.plans = [p for p in saved.get("plans", []) if p.get("entity") in self.devices]
        self.running = {e: u for e, u in saved.get("running", {}).items() if e in self.devices}
        self._fired = set()

    def data(self) -> Dict[str, Any]:
        return {"plans": self.plans, "running": self.running}

    def _entity(self, entity) -> str:
        if entity not in self.devices:
            raise ValueError("Gerät ist nicht für die Zeitschaltuhr freigegeben: " + str(entity))
        return entity

    @staticmethod
    def _minutes(value) -> int:
        m = int(value)
        if not 1 <= m <= MAX_MINUTES:
            raise ValueError("Dauer bitte 1 bis %d Minuten" % MAX_MINUTES)
        return m

    def on_for(self, entity, minutes, now: datetime) -> None:
        self.running[self._entity(entity)] = (now + timedelta(minutes=self._minutes(minutes))).timestamp()

    def save_plan(self, entity, start, minutes, days=None, plan_id=None) -> int:
        start = str(start)
        if not _TIME.match(start):
            raise ValueError("Uhrzeit bitte als HH:MM")
        days = sorted({int(d) for d in (days if days not in (None, []) else range(7))})
        if any(d < 0 or d > 6 for d in days):
            raise ValueError("Tage: 0 (Montag) bis 6 (Sonntag)")
        entry = {"entity": self._entity(entity), "start": start, "minutes": self._minutes(minutes), "days": days}
        ids = [p["id"] for p in self.plans]
        if plan_id not in (None, ""):
            entry["id"] = int(plan_id)
            if entry["id"] not in ids:
                raise ValueError("Diesen Zeitplan gibt es nicht")
            self.plans[ids.index(entry["id"])] = entry
        else:
            if len(self.plans) >= 100:
                raise ValueError("Zu viele Zeitpläne")
            entry["id"] = max(ids, default=0) + 1
            self.plans.append(entry)
        return entry["id"]

    def delete_plan(self, plan_id) -> None:
        keep = [p for p in self.plans if p["id"] != int(plan_id)]
        if len(keep) == len(self.plans):
            raise ValueError("Diesen Zeitplan gibt es nicht")
        self.plans = keep

    def starting(self, now: datetime) -> List[str]:
        """Geräte, deren Plan genau jetzt beginnt; setzt deren Ausschaltzeit."""
        out = []
        hm, stamp = now.strftime("%H:%M"), now.strftime("%Y-%m-%d %H:%M")
        for p in self.plans:
            key = (p["id"], stamp)
            if p["start"] == hm and now.weekday() in p["days"] and key not in self._fired:
                self._fired = {k for k in self._fired if k[1] == stamp} | {key}
                until = (now + timedelta(minutes=p["minutes"])).timestamp()
                self.running[p["entity"]] = max(until, self.running.get(p["entity"], 0))
                out.append(p["entity"])
        return out

    def expired(self, now: datetime) -> List[str]:
        return [e for e, u in self.running.items() if u <= now.timestamp()]
