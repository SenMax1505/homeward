"""Heizpläne für Thermostate, lokal in Home Assistant (zum Beispiel tado X über Matter).

Reine Logik ohne Home Assistant, damit sie getestet werden kann.

Regeln (wie bei den tado-Zeitplänen, aber ohne Cloud):
  1. Zeitplan: Je Wochentag Zeitpunkte mit Temperatur. Es gilt der zuletzt begonnene Zeitpunkt.
  2. Abwesend: Die Solltemperatur wird höchstens auf die Abwesend-Temperatur gesetzt.
  3. Fenster offen (länger als die Wartezeit): Frostschutz-Temperatur, bis das Fenster zu ist.
  4. Handeingriff: Stellt jemand am Thermostat oder in der App eine andere Temperatur ein,
     bleibt sie bis zum nächsten Zeitpunkt des Plans (oder bis sich Abwesenheit/Fenster ändert).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Optional

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Block:
    days: tuple
    start: time
    temp: float


@dataclass
class Settings:
    away_temp: float = 17.0
    frost_temp: float = 5.0
    window_delay_s: int = 60
    step: float = 0.5          # Schrittweite des Thermostats
    tolerance: float = 0.26    # Abweichung, ab der von "anders eingestellt" gesprochen wird
    settle_s: int = 90         # so lange wird nach einem Befehl nicht von Hand-Eingriff ausgegangen
    min_temp: float = 5.0
    max_temp: float = 30.0


@dataclass
class Decision:
    target: Optional[float]    # None = nichts senden
    reason: str                # schedule, away, window, override, settling, off, no_block, unavailable, ok
    desired: Optional[float] = None


def parse_time(text: str) -> time:
    hh, mm = str(text).strip().split(":")[:2]
    return time(int(hh), int(mm))


def active_block(blocks, now: datetime):
    """Zuletzt begonnener Zeitpunkt (auch von den Tagen davor). Gibt (Block, Beginn) oder (None, None)."""
    best = None
    best_start = None
    for back in range(0, 8):
        day = (now - timedelta(days=back)).date()
        wd = WEEKDAYS[day.weekday()]
        for b in blocks:
            if wd not in b.days:
                continue
            start = datetime.combine(day, b.start, tzinfo=now.tzinfo)
            if start <= now and (best_start is None or start > best_start):
                best, best_start = b, start
        if best is not None:
            break
    return best, best_start


def round_step(value: float, step: float) -> float:
    return round(round(value / step) * step, 2)


class RoomController:
    """Ein Raum. Merkt sich, was zuletzt gesendet wurde, um Handeingriffe zu erkennen."""

    def __init__(self, settings: Settings, away_temp: Optional[float] = None):
        self.settings = settings
        self.away_temp = away_temp
        self._key = None
        self._mode = None
        self._override = False
        self._last_commanded: Optional[float] = None
        self._commanded_at: Optional[datetime] = None
        self._open_since: Optional[datetime] = None

    def _window_active(self, now: datetime, any_open: bool) -> bool:
        if not any_open:
            self._open_since = None
            return False
        if self._open_since is None:
            self._open_since = now
        return (now - self._open_since).total_seconds() >= self.settings.window_delay_s

    def decide(self, now: datetime, blocks, current_target: Optional[float], hvac_state: str,
               away: bool, any_window_open: bool) -> Decision:
        s = self.settings
        window = self._window_active(now, any_window_open)

        if hvac_state in ("unavailable", "unknown", None):
            return Decision(None, "unavailable")
        if hvac_state == "off":
            # Wer das Thermostat ausgeschaltet hat, will es so. Nichts überschreiben.
            return Decision(None, "off")

        block, start = active_block(blocks, now)
        if block is None:
            return Decision(None, "no_block")

        desired = block.temp
        reason = "schedule"
        away_t = self.away_temp if self.away_temp is not None else s.away_temp
        if away:
            desired = min(desired, away_t)
            reason = "away"
        if window:
            desired = s.frost_temp
            reason = "window"
        desired = round_step(min(s.max_temp, max(s.min_temp, desired)), s.step)

        key = start.isoformat()
        mode = (away, window)
        changed = key != self._key or mode != self._mode
        self._key, self._mode = key, mode

        if changed:
            self._override = False
            return self._command(now, desired, current_target, reason)

        if self._commanded_at is not None and (now - self._commanded_at).total_seconds() < s.settle_s:
            return Decision(None, "settling", desired)

        if (self._last_commanded is not None and current_target is not None
                and abs(current_target - self._last_commanded) > s.tolerance):
            self._override = True
        if self._override:
            return Decision(None, "override", desired)

        return self._command(now, desired, current_target, reason)

    def _command(self, now, desired, current_target, reason):
        if current_target is not None and abs(current_target - desired) <= self.settings.tolerance:
            self._last_commanded = desired
            return Decision(None, reason, desired)
        self._last_commanded = desired
        self._commanded_at = now
        return Decision(desired, reason, desired)


def build_blocks(schedule_conf) -> list:
    """Aus der Einstellung (Liste mit days und times) die Zeitpunkte bauen."""
    blocks = []
    for entry in schedule_conf:
        days = tuple(d.lower()[:3] for d in entry["days"])
        for t in entry["times"]:
            blocks.append(Block(days, parse_time(t["at"]), float(t["temp"])))
    return blocks
