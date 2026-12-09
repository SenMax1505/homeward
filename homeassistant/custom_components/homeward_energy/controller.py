"""Überschuss-Steuerung: Wallbox und Wärmepumpe mit dem Strom, der übrig ist.

Reine Logik ohne Home Assistant, damit sie getestet werden kann.

Grundsatz: Erst die Hausbatterie voll machen (Mindestladestand), dann das Auto laden,
dann die Wärmepumpe anheben. Kein Flattern: Starten und Stoppen erst nach einer Wartezeit.
Fällt der Messwert aus, wird aus Sicherheit pausiert.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .chargemodes import Policy


@dataclass
class EnergyConfig:
    grid_import_positive: bool = True      # Netzleistung: plus = Bezug (True) oder plus = Einspeisung (False)
    battery_charge_positive: bool = True   # Batterieleistung: plus = laden (True) oder plus = entladen (False)
    voltage: float = 230.0
    phases: int = 3
    min_amps: int = 6
    max_amps: int = 16
    start_margin_w: float = 200.0          # Zuschlag zur kleinsten Ladeleistung, bevor gestartet wird
    ev_min_soc: float = 80.0               # Batterie muss mindestens so voll sein, bevor das Auto lädt
    start_delay_s: int = 120
    stop_delay_s: int = 300
    update_interval_s: int = 30            # Ladestrom höchstens so oft ändern
    hp_start_w: float = 2000.0             # Überschuss für die Wärmepumpe (nach dem Auto)
    hp_stop_w: float = 500.0
    hp_min_soc: float = 90.0
    hp_start_delay_s: int = 300
    hp_stop_delay_s: int = 600
    failsafe_s: int = 120                  # so lange ohne Messwert, dann pausieren
    battery_max_discharge_w: float = 0.0   # nur für Lade-Modi: so viel darf die Batterie ans Auto abgeben
    battery_floor_soc: float = 30.0


@dataclass
class Inputs:
    grid_w: Optional[float]                # Rohwert aus dem Zähler
    battery_soc: Optional[float] = None
    battery_w: Optional[float] = None
    ev_power_w: Optional[float] = None     # aktuelle Ladeleistung der Wallbox
    car_connected: Optional[bool] = None   # None = unbekannt (dann wird angenommen: ja)
    ev_charging_allowed: Optional[bool] = None  # Wallbox gerade freigegeben?
    hp_boost_on: Optional[bool] = None


@dataclass
class Action:
    kind: str                              # ev_current, ev_pause, ev_resume, hp_on, hp_off
    value: Optional[float] = None


@dataclass
class Result:
    actions: List[Action] = field(default_factory=list)
    surplus_w: Optional[float] = None
    ev_target_a: Optional[int] = None
    status: str = ""


class EnergyController:
    def __init__(self, cfg: EnergyConfig):
        self.cfg = cfg
        self._ev_on = False
        self._ev_above_since = None
        self._ev_below_since = None
        self._ev_last_update = None
        self._ev_last_amps = None
        self._hp_on = False
        self._hp_above_since = None
        self._hp_below_since = None
        self._bad_since = None

    # --- Hilfen ---
    def min_power_w(self) -> float:
        c = self.cfg
        return c.min_amps * c.voltage * c.phases

    @staticmethod
    def _held(since, now, seconds) -> bool:
        return since is not None and (now - since) >= seconds

    def _surplus(self, i: Inputs) -> float:
        """Einspeisung plus das, was Auto und (bei vollem Speicher) Batterie gerade aufnehmen."""
        c = self.cfg
        export = -i.grid_w if c.grid_import_positive else i.grid_w
        extra = i.ev_power_w or 0.0
        if i.battery_w is not None and i.battery_soc is not None and i.battery_soc >= c.ev_min_soc:
            charge = i.battery_w if c.battery_charge_positive else -i.battery_w
            if charge > 0:
                extra += charge
        return export + extra

    # --- Hauptschritt ---
    def _surplus_pol(self, i: Inputs, pol: Policy) -> float:
        c = self.cfg
        grid_import = i.grid_w if c.grid_import_positive else -i.grid_w
        excl = grid_import - (i.ev_power_w or 0.0)
        batt = 0.0
        if i.battery_w is not None:
            batt = i.battery_w if c.battery_charge_positive else -i.battery_w
        raw = -excl + batt
        solar = raw if pol.solar_ok else min(0.0, raw)
        d = c.battery_max_discharge_w if (pol.battery_ok and i.battery_soc is not None and i.battery_soc > c.battery_floor_soc) else 0.0
        s = max(0.0, solar + d + pol.grid_w)
        return max(s, pol.required_w) if pol.required_w else s

    def step(self, now: float, i: Inputs, policy: Optional[Policy] = None) -> Result:
        c = self.cfg
        res = Result()

        if i.grid_w is None:
            if self._bad_since is None:
                self._bad_since = now
            if now - self._bad_since >= c.failsafe_s:
                res.status = "failsafe"
                if self._ev_on or i.ev_charging_allowed:
                    res.actions.append(Action("ev_pause"))
                    self._ev_on = False
                if self._hp_on or i.hp_boost_on:
                    res.actions.append(Action("hp_off"))
                    self._hp_on = False
            else:
                res.status = "wartet auf Messwert"
            return res
        self._bad_since = None

        surplus = self._surplus(i) if policy is None else self._surplus_pol(i, policy)
        res.surplus_w = round(surplus, 1)
        soc = i.battery_soc
        soc_ok_ev = True if policy is not None else (soc is None or soc >= c.ev_min_soc)
        car_ok = i.car_connected is not False and not (policy is not None and policy.stop)

        # ---- Auto ----
        ev_alloc = 0.0
        if car_ok and soc_ok_ev:
            start_w = self.min_power_w() + c.start_margin_w
            stop_w = self.min_power_w()
            if not self._ev_on:
                if surplus >= start_w:
                    self._ev_above_since = self._ev_above_since if self._ev_above_since is not None else now
                    if self._held(self._ev_above_since, now, c.start_delay_s):
                        self._ev_on = True
                        self._ev_below_since = None
                        self._ev_last_update = None
                        res.actions.append(Action("ev_resume"))
                else:
                    self._ev_above_since = None
            if self._ev_on:
                if surplus < stop_w:
                    self._ev_below_since = self._ev_below_since if self._ev_below_since is not None else now
                    if self._held(self._ev_below_since, now, c.stop_delay_s):
                        self._ev_on = False
                        self._ev_above_since = None
                        self._ev_last_amps = None
                        res.actions.append(Action("ev_pause"))
                else:
                    self._ev_below_since = None
        else:
            if self._ev_on or i.ev_charging_allowed:
                res.actions.append(Action("ev_pause"))
            self._ev_on = False
            self._ev_above_since = None
            self._ev_below_since = None
            self._ev_last_amps = None

        if self._ev_on:
            amps = int(surplus // (c.voltage * c.phases))
            amps = max(c.min_amps, min(c.max_amps, amps))
            if policy is not None and policy.cap_w is not None:
                amps = max(c.min_amps, min(amps, int(policy.cap_w // (c.voltage * c.phases))))
            res.ev_target_a = amps
            ev_alloc = amps * c.voltage * c.phases
            due = self._ev_last_update is None or now - self._ev_last_update >= c.update_interval_s
            if due and amps != self._ev_last_amps:
                res.actions.append(Action("ev_current", amps))
                self._ev_last_amps = amps
                self._ev_last_update = now

        # ---- Wärmepumpe (was nach dem Auto übrig ist) ----
        left = surplus - ev_alloc
        if soc is not None and soc >= c.hp_min_soc and left >= c.hp_start_w:
            self._hp_above_since = self._hp_above_since if self._hp_above_since is not None else now
            self._hp_below_since = None
            if not self._hp_on and self._held(self._hp_above_since, now, c.hp_start_delay_s):
                self._hp_on = True
                res.actions.append(Action("hp_on"))
        else:
            self._hp_above_since = None
            if self._hp_on:
                if left < c.hp_stop_w or (soc is not None and soc < c.hp_min_soc - 5):
                    self._hp_below_since = self._hp_below_since if self._hp_below_since is not None else now
                    if self._held(self._hp_below_since, now, c.hp_stop_delay_s):
                        self._hp_on = False
                        self._hp_below_since = None
                        res.actions.append(Action("hp_off"))
                else:
                    self._hp_below_since = None

        res.status = "Auto lädt" if self._ev_on else ("Warte auf Überschuss" if car_ok and soc_ok_ev else "Batterie zuerst")
        if self._hp_on:
            res.status += ", Wärmepumpe angehoben"
        return res
