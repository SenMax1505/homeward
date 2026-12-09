"""Tests für homeward_heating (laufen ohne Home Assistant)."""

import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from custom_components.homeward.heating import parse_config, run_tick  # noqa: E402
from custom_components.homeward.heating.controller import (  # noqa: E402
    Block, RoomController, Settings, active_block, build_blocks, parse_time)
from fake_hass import FakeHass  # noqa: E402

TZ = timezone.utc
WORKDAY = ("mon", "tue", "wed", "thu", "fri")
BLOCKS = [Block(WORKDAY, parse_time("06:00"), 21), Block(WORKDAY, parse_time("08:30"), 18),
          Block(WORKDAY, parse_time("17:00"), 21), Block(WORKDAY, parse_time("22:30"), 17),
          Block(("sat", "sun"), parse_time("08:00"), 21), Block(("sat", "sun"), parse_time("23:00"), 17)]


def at(day, hh, mm=0, ss=0):
    # 2026-12-07 ist ein Montag
    return datetime(2026, 12, 7 + day, hh, mm, ss, tzinfo=TZ)


class ScheduleTests(unittest.TestCase):
    def test_active_block_and_wrap(self):
        b, _ = active_block(BLOCKS, at(0, 7, 0))
        self.assertEqual(b.temp, 21)
        b, _ = active_block(BLOCKS, at(0, 9, 0))
        self.assertEqual(b.temp, 18)
        b, _ = active_block(BLOCKS, at(1, 3, 0))      # Dienstag 03:00: noch der Plan vom Montagabend
        self.assertEqual(b.temp, 17)
        b, _ = active_block(BLOCKS, at(0, 1, 0))      # Montag 01:00: Sonntag 23:00
        self.assertEqual(b.temp, 17)
        b, _ = active_block(BLOCKS, at(5, 12, 0))     # Samstag
        self.assertEqual(b.temp, 21)

    def test_build_blocks(self):
        blocks = build_blocks([{"days": ["mon", "Tue"], "times": [{"at": "6:00", "temp": 20}]}])
        self.assertEqual(blocks[0].days, ("mon", "tue"))
        self.assertEqual(blocks[0].temp, 20.0)


class ControllerTests(unittest.TestCase):
    def ctl(self, **kw):
        return RoomController(Settings(**kw))

    def test_follows_schedule(self):
        c = self.ctl()
        d = c.decide(at(0, 6, 0), BLOCKS, 17, "heat", False, False)
        self.assertEqual((d.target, d.reason), (21.0, "schedule"))
        # Thermostat meldet 21: nichts mehr senden
        d = c.decide(at(0, 6, 1), BLOCKS, 21, "heat", False, False)
        self.assertIsNone(d.target)
        d = c.decide(at(0, 8, 30), BLOCKS, 21, "heat", False, False)
        self.assertEqual(d.target, 18.0)

    def test_manual_override_until_next_block(self):
        c = self.ctl()
        c.decide(at(0, 6, 0), BLOCKS, 17, "heat", False, False)           # sendet 21
        c.decide(at(0, 6, 10), BLOCKS, 21, "heat", False, False)
        d = c.decide(at(0, 6, 20), BLOCKS, 23, "heat", False, False)      # jemand dreht auf 23
        self.assertEqual((d.target, d.reason), (None, "override"))
        d = c.decide(at(0, 7, 0), BLOCKS, 23, "heat", False, False)
        self.assertEqual(d.reason, "override")                             # bleibt bis zum nächsten Zeitpunkt
        d = c.decide(at(0, 8, 30), BLOCKS, 23, "heat", False, False)
        self.assertEqual(d.target, 18.0)                                   # neuer Zeitpunkt gilt wieder

    def test_settling_is_not_override(self):
        c = self.ctl()
        c.decide(at(0, 6, 0), BLOCKS, 17, "heat", False, False)           # sendet 21, Thermostat noch alt
        d = c.decide(at(0, 6, 0, 30), BLOCKS, 17, "heat", False, False)
        self.assertEqual(d.reason, "settling")
        d = c.decide(at(0, 6, 5), BLOCKS, 21, "heat", False, False)
        self.assertNotEqual(d.reason, "override")

    def test_away_lowers_and_returns(self):
        c = self.ctl(away_temp=16)
        c.decide(at(0, 17, 0), BLOCKS, 17, "heat", False, False)          # 21
        d = c.decide(at(0, 17, 10), BLOCKS, 21, "heat", True, False)
        self.assertEqual((d.target, d.reason), (16.0, "away"))
        d = c.decide(at(0, 18, 0), BLOCKS, 16, "heat", False, False)
        self.assertEqual((d.target, d.reason), (21.0, "schedule"))

    def test_away_never_raises(self):
        c = self.ctl(away_temp=19)
        d = c.decide(at(0, 22, 30), BLOCKS, 21, "heat", True, False)      # Plan 17, abwesend 19: bleibt 17
        self.assertEqual(d.target, 17.0)

    def test_window_waits_then_frost_then_restores(self):
        c = self.ctl(window_delay_s=60)
        c.decide(at(0, 17, 0), BLOCKS, 21, "heat", False, False)
        d = c.decide(at(0, 17, 5, 0), BLOCKS, 21, "heat", False, True)    # Fenster geht auf
        self.assertIsNone(d.target)
        d = c.decide(at(0, 17, 6, 10), BLOCKS, 21, "heat", False, True)   # länger als 60 s offen
        self.assertEqual((d.target, d.reason), (5.0, "window"))
        d = c.decide(at(0, 17, 10), BLOCKS, 5, "heat", False, False)      # Fenster zu
        self.assertEqual((d.target, d.reason), (21.0, "schedule"))

    def test_short_window_opening_changes_nothing(self):
        c = self.ctl(window_delay_s=60)
        c.decide(at(0, 17, 0), BLOCKS, 21, "heat", False, False)
        c.decide(at(0, 17, 5, 0), BLOCKS, 21, "heat", False, True)
        d = c.decide(at(0, 17, 5, 30), BLOCKS, 21, "heat", False, False)
        self.assertIsNone(d.target)

    def test_off_and_unavailable_are_left_alone(self):
        c = self.ctl()
        self.assertEqual(c.decide(at(0, 7), BLOCKS, 5, "off", False, False).reason, "off")
        self.assertEqual(c.decide(at(0, 7), BLOCKS, None, "unavailable", False, False).reason, "unavailable")

    def test_limits_and_rounding(self):
        c = self.ctl(max_temp=22)
        d = c.decide(at(0, 6, 0), [Block(WORKDAY, parse_time("06:00"), 25.3)], 17, "heat", False, False)
        self.assertEqual(d.target, 22.0)


CONF = {
    "interval": 30, "away_temp": 17, "frost_temp": 5, "window_delay": 60,
    "away": {"entity": "alarm_control_panel.haus", "states": ["armed_away"]},
    "rooms": [{"name": "Bad", "climate": "climate.bad", "windows": ["binary_sensor.fenster_bad"],
               "schedule": [{"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "times": [{"at": "06:00", "temp": 22}, {"at": "22:00", "temp": 18}]}]}],
}


class WrapperTests(unittest.TestCase):
    def test_config_errors(self):
        for bad in (None, {}, {"rooms": []}, {"rooms": [{"name": "x", "climate": "light.x", "schedule": []}]},
                    {"interval": 1, "rooms": CONF["rooms"]},
                    {"rooms": [{"name": "x", "climate": "climate.x", "schedule": [{"days": ["xyz"], "times": [{"at": "06:00", "temp": 20}]}]}]},
                    {"rooms": [{"name": "x", "climate": "climate.x", "schedule": [{"days": ["mon"], "times": [{"at": "06:00", "temp": 40}]}]}]}):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                parse_config(bad)

    def test_tick_sends_temperature_and_reports(self):
        hass = FakeHass()
        hass.set("climate.bad", "heat", {"temperature": 18})
        hass.set("binary_sensor.fenster_bad", "off")
        hass.set("alarm_control_panel.haus", "disarmed")
        rt = parse_config(CONF)
        report = asyncio.run(run_tick(hass, rt, at(0, 7, 0)))
        self.assertEqual(hass.calls, [("climate", "set_temperature", {"entity_id": "climate.bad", "temperature": 22.0}, True)])
        self.assertEqual(report["Bad"]["grund"], "schedule")
        self.assertEqual(hass.states.get("sensor.homeward_heating_status").state, "ok")

    def test_tick_away_and_failed_call(self):
        hass = FakeHass()
        hass.set("climate.bad", "heat", {"temperature": 22})
        hass.set("alarm_control_panel.haus", "armed_away")
        rt = parse_config(CONF)
        asyncio.run(run_tick(hass, rt, at(0, 7, 0)))
        self.assertEqual(hass.calls[-1][2]["temperature"], 17.0)
        hass2 = FakeHass(fail=True)
        hass2.set("climate.bad", "heat", {"temperature": 10})
        rt2 = parse_config(CONF)
        report = asyncio.run(run_tick(hass2, rt2, at(0, 7, 0)))   # darf nicht abstürzen
        self.assertEqual(report["Bad"]["grund"], "fehler")

    def test_missing_entities(self):
        hass = FakeHass()
        rt = parse_config(CONF)
        report = asyncio.run(run_tick(hass, rt, at(0, 7, 0)))
        self.assertEqual(report["Bad"]["grund"], "unavailable")
        self.assertEqual(hass.calls, [])


if __name__ == "__main__":
    unittest.main()
