"""Pool: Pumpe, Heizung, Hubboden und Licht. Reine Logik ohne Home Assistant.

Regeln:
  1. Frostschutz: Außentemperatur unter der Grenze -> Pumpe läuft.
  2. Pumpe: läuft mit Solar-Überschuss. Fehlen bis zum Abend noch Laufstunden, läuft sie auch ohne.
  3. Heizung: nur bei laufender Pumpe, Wasser unter Zieltemperatur und genug Überschuss.
  4. Hubboden: fährt zu festen Uhrzeiten auf Zielpositionen, nicht solange jemand schwimmt.
  5. Licht: geht aus, wenn der Boden zufährt oder niemand schwimmt (Schwimm-Schalter aus).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from typing import List, Optional


@dataclass
class PoolConfig:
    min_run_hours: float = 6.0
    deadline: time = time(20, 0)          # bis dahin sollen die Stunden voll sein
    pump_w: float = 800.0                 # Überschuss, ab dem die Pumpe mit Solar läuft
    heat_w: float = 3000.0
    target_temp: float = 28.0
    frost_temp: float = 3.0
    floor_close_at: Optional[time] = time(22, 0)
    floor_open_at: Optional[time] = time(9, 0)
    floor_closed_pos: int = 100           # Position "zu" (Prozent, Home-Assistant-Cover)
    floor_open_pos: int = 0


@dataclass
class PoolInputs:
    surplus_w: Optional[float] = None
    outside_temp: Optional[float] = None
    water_temp: Optional[float] = None
    pump_on: Optional[bool] = None
    swimming: bool = False                # Schalter "jemand schwimmt"


@dataclass
class Action:
    kind: str                             # pump_on, pump_off, heat_on, heat_off, floor, light_off
    value: Optional[float] = None


@dataclass
class PoolResult:
    actions: List[Action] = field(default_factory=list)
    run_hours_today: float = 0.0
    status: str = ""


class PoolController:
    def __init__(self, cfg: PoolConfig):
        self.cfg = cfg
        self._day = None
        self._run_s = 0.0
        self._last = None
        self._pump = None
        self._heat = None
        self._floor_key = None

    def step(self, now: datetime, i: PoolInputs) -> PoolResult:
        c = self.cfg
        res = PoolResult()
        if self._day != now.date():
            self._day, self._run_s = now.date(), 0.0
        if self._last is not None and i.pump_on:
            self._run_s += max(0.0, min(300.0, (now - self._last).total_seconds()))
        self._last = now
        res.run_hours_today = round(self._run_s / 3600, 2)

        frost = i.outside_temp is not None and i.outside_temp <= c.frost_temp
        solar = i.surplus_w is not None and i.surplus_w >= c.pump_w
        missing = self._run_s < c.min_run_hours * 3600
        late = now.time() >= c.deadline
        if self._pump is None:
            self._pump = bool(i.pump_on)
        if self._heat is None:
            self._heat = False
        want_pump = frost or solar or (missing and late)
        if want_pump != self._pump:
            self._pump = want_pump
            res.actions.append(Action("pump_on" if want_pump else "pump_off"))

        want_heat = bool(want_pump and not frost and i.water_temp is not None and i.water_temp < c.target_temp
                         and i.surplus_w is not None and i.surplus_w >= c.heat_w)
        if want_heat != self._heat:
            self._heat = want_heat
            res.actions.append(Action("heat_on" if want_heat else "heat_off"))

        t = now.time().replace(second=0, microsecond=0)
        for at, pos, name in ((c.floor_close_at, c.floor_closed_pos, "zu"), (c.floor_open_at, c.floor_open_pos, "auf")):
            if at is not None and t == at and self._floor_key != (now.date(), name) and not i.swimming:
                self._floor_key = (now.date(), name)
                if name == "zu":
                    res.actions.append(Action("light_off"))
                res.actions.append(Action("floor", pos))

        res.status = "Frostschutz" if frost else ("Pumpe läuft" if want_pump else "Pumpe aus")
        if want_heat:
            res.status += ", Heizung"
        return res
