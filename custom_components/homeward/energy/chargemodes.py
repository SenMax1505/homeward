"""Lade-Modi für den Schnelllader. Reine Logik ohne Home Assistant.

Modus            Quelle
aus              nichts, Laden stoppt
gesperrt         Laden nicht zulassen (wie aus, auch für Wallbox-Freigabe)
fest             feste Leistung, z. B. 3 kW, egal woher (Leistung aus power_entity)
solar            nur Solar-Überschuss
batterie         nur Hausbatterie
solar_batterie   Solar und Batterie (Standard)
netz             nur aus dem Netz (bis zur eingestellten Netzgrenze)
max              egal woher, so schnell wie möglich
eco              nur Solar, langsam (Leistungsgrenze eco_w)
tarif            Solar und Batterie; Netz nur, solange der Strompreis niedrig genug ist
bis_uhrzeit      bis zur Zielzeit die gewünschte Energie laden: so langsam wie möglich, mit Solar und
                 günstigem Strom, und rechtzeitig aus dem Netz, wenn es sonst nicht reicht
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

MODES = ("aus", "gesperrt", "fest", "solar", "batterie", "solar_batterie", "netz", "max", "eco", "tarif", "bis_uhrzeit")


@dataclass
class ModeConfig:
    grid_limit_w: float = 50000.0         # erlaubter Netzbezug, wenn das Netz genutzt werden darf
    eco_w: float = 4000.0                 # Leistungsgrenze im Eco-Modus
    max_price: Optional[float] = None     # Preis je kWh, bis zu dem Netzstrom als günstig gilt
    max_w: float = 50000.0
    min_w: float = 5000.0
    slack_h: float = 1.0                  # so viel Reserve vor der Zielzeit, bevor erzwungen wird
    margin: float = 1.05                  # 5 % Sicherheitszuschlag bei der benötigten Leistung


@dataclass
class PolicyInputs:
    price: Optional[float] = None         # aktueller Strompreis je kWh
    deadline: Optional[datetime] = None
    remaining_kwh: Optional[float] = None
    fixed_w: Optional[float] = None       # für Modus fest


@dataclass
class Policy:
    solar_ok: bool = True
    battery_ok: bool = True
    grid_w: float = 0.0                   # erlaubter Netzbezug fürs Laden
    cap_w: Optional[float] = None         # Leistungsgrenze
    required_w: Optional[float] = None    # diese Leistung muss erreicht werden (egal woher, im Rahmen der Netzgrenze)
    stop: bool = False
    reason: str = ""


def _cheap(c: ModeConfig, price: Optional[float]) -> bool:
    return c.max_price is not None and price is not None and price <= c.max_price


def decide(mode: str, now: datetime, i: PolicyInputs, c: ModeConfig) -> Policy:
    if mode not in MODES:
        return Policy(stop=True, reason=f"unbekannter Modus {mode}")
    if mode == "aus":
        return Policy(stop=True, reason="aus")
    if mode == "gesperrt":
        return Policy(stop=True, reason="Laden gesperrt")
    if mode == "fest":
        if not i.fixed_w or i.fixed_w <= 0:
            return Policy(stop=True, reason="feste Leistung fehlt")
        w = min(c.max_w, float(i.fixed_w))
        return Policy(True, True, c.grid_limit_w, cap_w=w, required_w=w, reason=f"fest {w / 1000:.1f} kW")
    if mode == "solar":
        return Policy(True, False, 0.0, reason="nur Solar")
    if mode == "batterie":
        return Policy(False, True, 0.0, reason="nur Batterie")
    if mode == "solar_batterie":
        return Policy(True, True, 0.0, reason="Solar und Batterie")
    if mode == "netz":
        return Policy(False, False, c.grid_limit_w, reason="nur Netz")
    if mode == "max":
        return Policy(True, True, c.grid_limit_w, reason="egal woher")
    if mode == "eco":
        return Policy(True, False, 0.0, cap_w=c.eco_w, reason="Eco")
    if mode == "tarif":
        cheap = _cheap(c, i.price)
        return Policy(True, True, c.grid_limit_w if cheap else 0.0, reason="Netz günstig" if cheap else "Netz zu teuer")

    # bis_uhrzeit
    if i.deadline is None or i.remaining_kwh is None:
        return Policy(True, True, 0.0, reason="bis Uhrzeit: Zielzeit oder Energie fehlt, nur Solar und Batterie")
    if i.remaining_kwh <= 0:
        return Policy(stop=True, reason="Ziel erreicht")
    hours_left = (i.deadline - now).total_seconds() / 3600.0
    if hours_left <= 0:
        return Policy(True, True, c.grid_limit_w, required_w=c.max_w, reason="Zielzeit überschritten, voll laden")
    required = min(c.max_w, max(c.min_w, i.remaining_kwh * 1000.0 / hours_left * c.margin))
    needed_h_at_max = i.remaining_kwh * 1000.0 / c.max_w
    must_start = hours_left - needed_h_at_max <= c.slack_h
    cheap = _cheap(c, i.price)
    if must_start or cheap:
        return Policy(True, True, c.grid_limit_w, cap_w=None if must_start else required,
                      required_w=required, reason="Zielzeit sichern" if must_start else "günstiger Strom")
    return Policy(True, True, 0.0, reason="wartet auf Solar oder günstigen Strom")
