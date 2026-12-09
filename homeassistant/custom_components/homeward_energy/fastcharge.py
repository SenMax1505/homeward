"""Lastmanagement für einen Schnelllader (zum Beispiel Alpitronic Hypercharger, bis 50 kW).

Reine Logik ohne Home Assistant, damit sie getestet werden kann.

Idee: Der Schnelllader bekommt so viel Leistung, wie Solar, Hausbatterie und der erlaubte
Netzbezug hergeben, höchstens die eingestellte Höchstleistung. Steigt die Leistung, dann in
Stufen (Rampe). Fällt sie, dann sofort. Die Batterie wird nur bis zum Mindestladestand genutzt.

Rechnung (Netzbezug plus, Batterie laden plus):
    ohne_lader   = netz - lader
    verfuegbar   = -ohne_lader + batterie_laden + entladeerlaubnis + netzbezug_erlaubt
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .chargemodes import Policy


@dataclass
class FastConfig:
    max_w: float = 50000.0
    min_w: float = 5000.0                 # darunter wird nicht geladen
    battery_floor_soc: float = 30.0       # darunter gibt die Batterie nichts mehr ab
    battery_max_discharge_w: float = 20000.0
    grid_import_limit_w: float = 0.0      # so viel Netzbezug ist fürs Laden erlaubt (0 = nur Solar und Batterie)
    ramp_up_w: float = 5000.0             # höchstens so viel mehr je Durchlauf
    resolution_w: float = 100.0
    min_change_w: float = 500.0           # kleinere Änderungen werden nicht gesendet
    start_delay_s: int = 30
    stop_delay_s: int = 120
    failsafe_s: int = 60
    main_limit_w: Optional[float] = None  # harte Grenze für den Netzbezug (Hausanschluss); darüber wird sofort gedrosselt
    grid_import_positive: bool = True
    battery_charge_positive: bool = True


@dataclass
class FastResult:
    setpoint_w: Optional[float]           # None = nichts senden
    available_w: Optional[float]
    status: str


class FastCharger:
    def __init__(self, cfg: FastConfig):
        self.cfg = cfg
        self._on = False
        self._current = 0.0               # zuletzt gesendeter Sollwert
        self._above_since = None
        self._below_since = None
        self._bad_since = None

    def available_w(self, grid_w, soc, battery_w, charger_w, grid_ok: bool = True) -> float:
        c = self.cfg
        grid_import = grid_w if c.grid_import_positive else -grid_w
        excl = grid_import - (charger_w or 0.0)
        batt_charge = 0.0
        if battery_w is not None:
            batt_charge = battery_w if c.battery_charge_positive else -battery_w
        discharge = c.battery_max_discharge_w if (soc is not None and soc > c.battery_floor_soc) else 0.0
        return -excl + batt_charge + discharge + (c.grid_import_limit_w if grid_ok else 0.0)

    def available_pol(self, grid_w, soc, battery_w, charger_w, pol: Policy) -> float:
        """Verfügbare Leistung nach Lade-Modus (welche Quellen erlaubt sind)."""
        c = self.cfg
        grid_import = grid_w if c.grid_import_positive else -grid_w
        excl = grid_import - (charger_w or 0.0)
        batt_charge = 0.0
        if battery_w is not None:
            batt_charge = battery_w if c.battery_charge_positive else -battery_w
        raw = -excl + batt_charge                       # Solar minus Hausverbrauch
        solar_part = raw if pol.solar_ok else min(0.0, raw)
        discharge = c.battery_max_discharge_w if (pol.battery_ok and soc is not None and soc > c.battery_floor_soc) else 0.0
        return max(0.0, solar_part + discharge + pol.grid_w)

    def step(self, now: float, grid_w: Optional[float], soc: Optional[float], battery_w: Optional[float],
             charger_w: Optional[float], car_connected: Optional[bool], grid_ok: bool = True,
             policy: Optional[Policy] = None) -> FastResult:
        c = self.cfg
        if grid_w is None:
            self._bad_since = now if self._bad_since is None else self._bad_since
            if now - self._bad_since >= c.failsafe_s:
                return self._stop("failsafe")
            return FastResult(None, None, "wartet auf Messwert")
        self._bad_since = None

        if policy is not None and policy.stop:
            self._above_since = self._below_since = None
            return self._stop(policy.reason)
        if policy is not None:
            avail = self.available_pol(grid_w, soc, battery_w, charger_w, policy)
            if policy.required_w:
                avail = max(avail, policy.required_w)
        else:
            avail = self.available_w(grid_w, soc, battery_w, charger_w, grid_ok)
        cap = c.max_w if (policy is None or policy.cap_w is None) else min(c.max_w, max(policy.cap_w, c.min_w))
        if car_connected is False:
            self._above_since = self._below_since = None
            return self._stop("kein Auto")

        if not self._on:
            if avail >= c.min_w:
                self._above_since = now if self._above_since is None else self._above_since
                if now - self._above_since >= c.start_delay_s:
                    self._on = True
                    self._below_since = None
                    target = min(avail, cap, c.min_w + c.ramp_up_w)
                    return self._send(max(c.min_w, target), avail, "startet")
            else:
                self._above_since = None
            return FastResult(None, avail, "wartet auf Leistung")

        # läuft
        grid_import = grid_w if c.grid_import_positive else -grid_w
        if c.main_limit_w is not None and grid_import > c.main_limit_w:
            over = grid_import - c.main_limit_w
            new = (charger_w if charger_w is not None else self._current) - over
            if new < c.min_w:
                self._on = False
                self._above_since = None
                return self._stop("Hausanschluss-Schutz", avail)
            return self._send(min(new, self._current), avail, "gedrosselt (Hausanschluss)")
        if avail < c.min_w:
            self._below_since = now if self._below_since is None else self._below_since
            if now - self._below_since >= c.stop_delay_s:
                self._on = False
                self._above_since = None
                return self._stop("zu wenig Leistung", avail)
            return self._send(c.min_w, avail, "läuft auf Minimum")
        self._below_since = None
        target = min(avail, cap)
        if c.main_limit_w is not None:           # nie über die Hausanschluss-Grenze hinaus hochfahren
            headroom = c.main_limit_w - grid_import
            target = min(target, (charger_w if charger_w is not None else self._current) + max(0.0, headroom))
        if target > self._current:
            target = min(target, self._current + c.ramp_up_w)
        return self._send(target, avail, "lädt")

    def _round(self, w: float) -> float:
        r = self.cfg.resolution_w
        return round(w / r) * r

    def _send(self, target: float, avail: float, status: str) -> FastResult:
        c = self.cfg
        target = self._round(max(0.0, min(target, c.max_w)))
        if self._current == 0.0 or abs(target - self._current) >= c.min_change_w or target < self._current - 1:
            if target != self._current:
                self._current = target
                return FastResult(target, avail, status)
        return FastResult(None, avail, status)

    def _stop(self, status: str, avail: Optional[float] = None) -> FastResult:
        self._on = False
        if self._current != 0.0:
            self._current = 0.0
            return FastResult(0.0, avail, status)
        return FastResult(None, avail, status)
