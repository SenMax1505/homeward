"""Tests für homeward_energy (laufen ohne Home Assistant)."""

import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from custom_components.homeward.energy import parse_config, run_tick  # noqa: E402
from custom_components.homeward.energy.controller import (  # noqa: E402
    EnergyConfig, EnergyController, Inputs)
from fake_hass import FakeHass  # noqa: E402


def kinds(res):
    return [(a.kind, a.value) for a in res.actions]


class ControllerTests(unittest.TestCase):
    def make(self, **kw):
        return EnergyController(EnergyConfig(**kw))

    def run_for(self, c, t0, seconds, inputs, step=10):
        out = []
        for t in range(t0, t0 + seconds + 1, step):
            out.append((t, c.step(t, inputs)))
        return out

    def test_no_start_without_enough_surplus(self):
        c = self.make()
        res = self.run_for(c, 0, 600, Inputs(grid_w=-3000, battery_soc=95))   # 3 kW < 4,14 kW + Zuschlag
        self.assertTrue(all(a.kind not in ("ev_resume", "ev_current") for _, r in res for a in r.actions))

    def test_starts_after_delay_and_sets_current(self):
        c = self.make()
        res = self.run_for(c, 0, 200, Inputs(grid_w=-6000, battery_soc=95))
        first = next(t for t, r in res if any(a.kind == "ev_resume" for a in r.actions))
        self.assertGreaterEqual(first, 120)
        self.assertLessEqual(first, 130)
        amps = [a.value for _, r in res for a in r.actions if a.kind == "ev_current"]
        self.assertEqual(amps[0], 8)                      # 6000 W / (230*3) = 8 A

    def test_battery_first(self):
        c = self.make(ev_min_soc=80)
        res = self.run_for(c, 0, 600, Inputs(grid_w=-9000, battery_soc=50))
        self.assertTrue(all(a.kind not in ("ev_resume", "ev_current") for _, r in res for a in r.actions))
        self.assertTrue(res[-1][1].status.startswith("Batterie zuerst"))

    def test_current_follows_surplus_with_limits(self):
        c = self.make()
        self.run_for(c, 0, 150, Inputs(grid_w=-6000, battery_soc=95))
        r = c.step(200, Inputs(grid_w=-9000 + 5520, battery_soc=95, ev_power_w=5520))    # Überschuss insgesamt 9000 W
        self.assertIn(("ev_current", 13), kinds(r))
        r = c.step(260, Inputs(grid_w=-30000, battery_soc=95, ev_power_w=9000))          # sehr viel: begrenzt auf 16 A
        self.assertIn(("ev_current", 16), kinds(r))

    def test_ev_power_counts_as_available(self):
        c = self.make()
        i = Inputs(grid_w=0, battery_soc=95, ev_power_w=5000)
        self.assertEqual(c.step(0, i).surplus_w, 5000)

    def test_stop_only_after_delay(self):
        c = self.make(stop_delay_s=300)
        self.run_for(c, 0, 150, Inputs(grid_w=-6000, battery_soc=95))
        res = self.run_for(c, 160, 400, Inputs(grid_w=500, battery_soc=95, ev_power_w=0), step=20)
        stop = next(t for t, r in res if any(a.kind == "ev_pause" for a in r.actions))
        self.assertGreaterEqual(stop - 160, 300)

    def test_dip_does_not_stop(self):
        c = self.make(stop_delay_s=300)
        self.run_for(c, 0, 150, Inputs(grid_w=-6000, battery_soc=95))
        res = self.run_for(c, 160, 100, Inputs(grid_w=2000, battery_soc=95), step=10)
        res += self.run_for(c, 270, 200, Inputs(grid_w=-6000, battery_soc=95), step=10)
        self.assertTrue(all(a.kind != "ev_pause" for _, r in res for a in r.actions))

    def test_no_car_no_charging(self):
        c = self.make()
        res = self.run_for(c, 0, 400, Inputs(grid_w=-9000, battery_soc=95, car_connected=False))
        self.assertTrue(all(a.kind not in ("ev_resume", "ev_current") for _, r in res for a in r.actions))

    def test_failsafe_pauses_after_timeout(self):
        c = self.make(failsafe_s=120)
        self.run_for(c, 0, 150, Inputs(grid_w=-6000, battery_soc=95))
        r = c.step(200, Inputs(grid_w=None, battery_soc=95))
        self.assertEqual(r.actions, [])                   # noch kurz abwarten
        r = c.step(330, Inputs(grid_w=None, battery_soc=95))
        self.assertEqual(kinds(r), [("ev_pause", None)])

    def test_sign_options(self):
        c = self.make(grid_import_positive=False)
        self.assertEqual(c.step(0, Inputs(grid_w=3000)).surplus_w, 3000)
        c2 = self.make(battery_charge_positive=False)
        r = c2.step(0, Inputs(grid_w=-1000, battery_soc=95, battery_w=-2000))   # minus = laden
        self.assertEqual(r.surplus_w, 3000)

    def test_heatpump_after_ev(self):
        c = self.make()
        res = self.run_for(c, 0, 700, Inputs(grid_w=-2500, battery_soc=95, car_connected=False))
        self.assertTrue(any(a.kind == "hp_on" for _, r in res for a in r.actions))
        res = self.run_for(c, 710, 900, Inputs(grid_w=300, battery_soc=95, car_connected=False), step=30)
        self.assertTrue(any(a.kind == "hp_off" for _, r in res for a in r.actions))

    def test_heatpump_needs_full_battery(self):
        c = self.make(hp_min_soc=90)
        res = self.run_for(c, 0, 800, Inputs(grid_w=-3000, battery_soc=70, car_connected=False))
        self.assertTrue(all(a.kind != "hp_on" for _, r in res for a in r.actions))


CONF = {
    "interval": 10, "grid_power": "sensor.netz", "battery_soc": "sensor.batterie", "battery_power": "sensor.batterie_w",
    "ev_min_soc": 80,
    "wallbox": {"power": "sensor.wallbox_leistung", "max_current_entity": "number.wallbox_strom",
                "pause_switch": "switch.wallbox_pause", "car_connected": "binary_sensor.auto"},
    "heatpump": {"boost_switch": "switch.wp_boost"},
}


class WrapperTests(unittest.TestCase):
    def hass(self, grid="-6000", soc="95"):
        h = FakeHass()
        h.set("sensor.netz", grid, {"unit_of_measurement": "W"})
        h.set("sensor.batterie", soc)
        h.set("sensor.batterie_w", "0", {"unit_of_measurement": "W"})
        h.set("sensor.wallbox_leistung", "0", {"unit_of_measurement": "kW"})
        h.set("number.wallbox_strom", "6")
        h.set("switch.wallbox_pause", "off")
        h.set("binary_sensor.auto", "on")
        h.set("switch.wp_boost", "off")
        return h

    def test_config_errors(self):
        for bad in (None, {}, {"grid_power": "sensor.x", "wallbox": {"phases": 3}},
                    {"grid_power": "sensor.x", "wallbox": {"max_current_entity": "number.x", "phases": 4}},
                    {"grid_power": "sensor.x", "wallbox": {"max_current_entity": "number.x", "min_current": 20, "max_current": 10}},
                    {"grid_power": "sensor.x", "interval": 1}):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                parse_config(bad)

    def test_full_cycle_sets_wallbox(self):
        h = self.hass()
        rt = parse_config(CONF)
        for t in range(0, 200, 10):
            asyncio.run(run_tick(h, rt, t))
        calls = [(d, s, data) for d, s, data, _ in h.calls]
        self.assertIn(("switch", "turn_on", {"entity_id": "switch.wallbox_pause"}), calls)
        self.assertIn(("number", "set_value", {"entity_id": "number.wallbox_strom", "value": 8}), calls)
        self.assertEqual(h.states.get("sensor.homeward_energy_surplus").attributes["unit_of_measurement"], "W")
        self.assertEqual(h.states.get("sensor.homeward_energy_status").state, "Auto lädt")

    def test_unavailable_sensor_leads_to_failsafe(self):
        h = self.hass(grid="unavailable")
        rt = parse_config(CONF)
        h.states.get("switch.wallbox_pause").state = "on"
        for t in range(0, 200, 10):
            asyncio.run(run_tick(h, rt, t))
        self.assertIn(("switch", "turn_off", {"entity_id": "switch.wallbox_pause"}), [(d, s, x) for d, s, x, _ in h.calls])

    def test_failed_call_does_not_crash(self):
        h = self.hass()
        h.fail = True
        rt = parse_config(CONF)
        for t in range(0, 200, 10):
            asyncio.run(run_tick(h, rt, t))     # keine Ausnahme


if __name__ == "__main__":
    unittest.main()
