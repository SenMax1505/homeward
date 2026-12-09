"""Homeward Klingel: reine Logik ohne Home Assistant, damit sie getestet werden kann.

Klingeltaster (einer je Wohnung und Eingang). Drückt jemand, klingelt es nur in dieser Wohnung.
Auf dem Handy kommt das Bild der Tür, an der geklingelt wurde, mit "Öffnen" und "Nächste Tür".
"Nächste Tür" folgt einem festgelegten Weg je Klingel, zum Beispiel
Gartentor -> Haustür -> Wohnungstür oder Garagentor -> Kellergaragentür -> Wohnungstür.
Türen ohne Kamera (z. B. Wohnungstür nur mit Motorschloss) erscheinen ohne Bild, nur mit "Öffnen".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple


@dataclass
class Door:
    key: str                       # kurzer Name ohne Leerzeichen, z. B. "haustuer"
    name: str                      # Anzeigename, z. B. "Haustür"
    camera: Optional[str] = None   # camera.* oder None (Tür ohne Kamera)
    unlock: Optional[str] = None   # button.* oder lock.*


@dataclass
class Bell:
    entity: str                    # binary_sensor.* (KNX-Klingeltaster)
    door: str                      # Tür, an der der Taster sitzt
    route: List[str] = field(default_factory=list)   # Reihenfolge für "Nächste Tür"


@dataclass
class Apartment:
    key: str
    name: str                       # z. B. "Familie Muster" oder "2. Stock"
    bell: Optional[str] = None      # Kurzform: ein Taster ...
    door: Optional[str] = None      # ... an dieser Tür
    notify: List[str] = field(default_factory=list)     # notify.mobile_app_*
    speakers: List[str] = field(default_factory=list)   # media_player.* (HomePods)
    lights: List[str] = field(default_factory=list)     # light.* zum kurzen Blinken
    viewer: Optional[str] = None                        # optional: Bildschirm, der eingeschaltet wird
    bells: List[Bell] = field(default_factory=list)     # mehrere Eingänge mit eigenem Weg
    tv: Optional[Dict] = None   # {entity: media_player.*, source: "Apple TV", off_after: 90}


@dataclass
class Action:
    kind: str               # notify, announce, flash, doorbell, unlock, viewer, describe
    target: str = ""
    data: Dict = field(default_factory=dict)


class DoorbellController:
    def __init__(self, doors: List[Door], apartments: List[Apartment], cooldown_s: int = 10):
        if not doors:
            raise ValueError("mindestens eine Tür nötig")
        self.doors = doors
        self.door_by_key = {d.key: d for d in doors}
        self.apartments = apartments
        self.by_key = {a.key: a for a in apartments}
        self.by_bell: Dict[str, Tuple[Apartment, int]] = {}
        for a in apartments:
            if a.bell:
                a.bells = [Bell(a.bell, a.door or "")] + list(a.bells)
            for i, b in enumerate(a.bells):
                if b.door not in self.door_by_key:
                    raise ValueError(f"Tür '{b.door}' der Wohnung '{a.name}' gibt es nicht")
                if not b.route:
                    b.route = [b.door] + [d.key for d in doors if d.key != b.door]
                elif b.route[0] != b.door:
                    b.route = [b.door] + [k for k in b.route if k != b.door]
                for k in b.route:
                    if k not in self.door_by_key:
                        raise ValueError(f"Tür '{k}' im Weg der Wohnung '{a.name}' gibt es nicht")
                if b.entity in self.by_bell:
                    raise ValueError(f"Klingeltaster '{b.entity}' doppelt")
                self.by_bell[b.entity] = (a, i)
            if not a.bells:
                raise ValueError(f"Wohnung '{a.name}' hat keinen Klingeltaster")
        self.cooldown = timedelta(seconds=cooldown_s)
        self._last: Dict[str, datetime] = {}

    # ---------- Hilfen ----------
    def _notify(self, apt: Apartment, bell_idx: int, door: Door, text: str, title: str) -> List[Action]:
        acts = []
        buttons = []
        if door.unlock:
            buttons.append({"action": f"HOMEWARD_OPEN:{door.key}:{apt.key}:{bell_idx}", "title": "Öffnen"})
        if len(apt.bells[bell_idx].route) > 1:
            buttons.append({"action": f"HOMEWARD_NEXT:{door.key}:{apt.key}:{bell_idx}", "title": "Nächste Tür"})
        for n in apt.notify:
            data = {"tag": f"homeward_klingel_{apt.key}", "actions": buttons}
            if door.camera:
                data["image"] = f"/api/camera_proxy/{door.camera}"
                data["entity_id"] = door.camera
            acts.append(Action("notify", n, {"title": title, "message": text, "data": data}))
        return acts

    def route_of(self, apt_key: str, bell_idx: int) -> List[str]:
        return self.by_key[apt_key].bells[bell_idx].route

    def next_door(self, door_key: str, route: Optional[List[str]] = None) -> Door:
        keys = route or [d.key for d in self.doors]
        i = keys.index(door_key) if door_key in keys else -1
        return self.door_by_key[keys[(i + 1) % len(keys)]]

    # ---------- Ereignisse ----------
    def bell_pressed(self, bell_entity: str, now: datetime, who: Optional[str] = None) -> List[Action]:
        """Ein Klingeltaster wurde gedrückt. who = Text der Bilderkennung, falls vorhanden."""
        hit = self.by_bell.get(bell_entity)
        if hit is None:
            return []
        apt, idx = hit
        last = self._last.get(apt.key)
        if last is not None and now - last < self.cooldown:
            return []   # mehrfaches Drücken nicht mehrfach melden
        self._last[apt.key] = now
        door = self.door_by_key[apt.bells[idx].door]
        if who:
            text = f"{who} klingelt bei {apt.name} an der {door.name}."
        else:
            text = f"Es klingelt bei {apt.name} an der {door.name}."
        acts = [Action("doorbell", apt.key, {"door": door.key})]
        acts += self._notify(apt, idx, door, text, door.name)
        for s in apt.speakers:
            acts.append(Action("announce", s, {"message": text}))
        for l in apt.lights:
            acts.append(Action("flash", l))
        if apt.viewer:
            acts.append(Action("viewer", apt.viewer, {"camera": door.camera}))
        if apt.tv and apt.tv.get("entity"):
            acts.append(Action("tv", apt.tv["entity"], {"source": apt.tv.get("source", "Apple TV"),
                                                         "off_after": int(apt.tv.get("off_after", 90))}))
        return acts

    def describe_request(self, bell_entity: str) -> Optional[Action]:
        """Welches Kamerabild die Bilderkennung ansehen soll (None bei Tür ohne Kamera)."""
        hit = self.by_bell.get(bell_entity)
        if hit is None:
            return None
        apt, idx = hit
        cam = self.door_by_key[apt.bells[idx].door].camera
        return Action("describe", cam) if cam else None

    def phone_action(self, action: str) -> List[Action]:
        """Knopf in der Handy-Mitteilung gedrückt."""
        parts = action.split(":")
        if len(parts) == 3:
            parts.append("0")   # ältere Mitteilungen ohne Klingel-Nummer
        if len(parts) != 4:
            return []
        kind, door_key, apt_key, idx_s = parts
        apt = self.by_key.get(apt_key)
        door = self.door_by_key.get(door_key)
        try:
            idx = int(idx_s)
        except ValueError:
            return []
        if apt is None or door is None or not 0 <= idx < len(apt.bells):
            return []
        if kind == "HOMEWARD_OPEN":
            return [Action("unlock", door.unlock, {"door": door.key})] if door.unlock else []
        if kind == "HOMEWARD_NEXT":
            nd = self.next_door(door.key, apt.bells[idx].route)
            text = f"{nd.name}" + ("" if nd.camera else " (ohne Kamera)")
            return self._notify(apt, idx, nd, text, nd.name)
        return []
