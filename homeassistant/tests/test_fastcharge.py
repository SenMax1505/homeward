"""Tests für das Lastmanagement des Schnelladers (laufen ohne Home Assistant)."""

import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from custom_components.homeward.energy import parse_config, run_tick  # noqa: E402
from custom_components.homeward.energy.fastcharge import FastCharger, FastConfig  # noqa: E402
from fake_hass import FakeHass  # noqa: E402


class FastTests(unittest.TestCase):
    def sim(self, c, seconds, grid, soc=80, batt=0, car=True, charger_model=True, start=0, step=10):
        """Einfache Simulation: der Lader nimmt, was ihm zugeteilt wurde. grid ist der Netzbezug OHNE Lader."""
        setpoint = 0.0
        log = []
        for t in range(start, start + seconds + 1, step):
            g = grid + setpoint
            r = c.step(t, g, soc, batt, setpoint, car)
            if r.setpoint_w is not None:
                setpoint = r.setpoint_w
            log.append((t, setpoint, r))
        return log

    def test_no_start_without_power(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=0))
        log = self.sim(c, 300, grid=-2000)
        self.assertTrue(all(sp == 0 for _, sp, _ in log))

    def test_starts_after_delay_then_ramps(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=0))
        log = self.sim(c, 200, grid=-30000)
        first = next(t for t, sp, _ in log if sp > 0)
        self.assertGreaterEqual(first, 30)
        sp = [x for _, x, _ in log]
        self.assertEqual(sp[-1], 30000)
        steps = [b - a for a, b in zip(sp, sp[1:]) if b > a and a > 0]
        self.assertTrue(all(s <= 5000 for s in steps), steps)

    def test_battery_and_solar_reach_50kw(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=25000))
        log = self.sim(c, 300, grid=-26000, soc=80)           # 26 kW Solar-Überschuss + 25 kW Batterie
        self.assertEqual(log[-1][1], 50000)

    def test_never_above_max(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=25000))
        log = self.sim(c, 300, grid=-90000, soc=80)
        self.assertTrue(all(sp <= 50000 for _, sp, _ in log))

    def test_battery_floor_blocks_discharge(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=25000, battery_floor_soc=30))
        log = self.sim(c, 300, grid=-6000, soc=25)
        self.assertEqual(log[-1][1], 6000)                    # nur Solar, keine Batterie
        c2 = FastCharger(FastConfig(battery_max_discharge_w=25000, battery_floor_soc=30))
        log2 = self.sim(c2, 300, grid=-6000, soc=60)
        self.assertEqual(log2[-1][1], 31000)

    def test_grid_limit_adds_power(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=0, grid_import_limit_w=10000))
        log = self.sim(c, 300, grid=0)                        # kein Solar, 10 kW Netz erlaubt
        self.assertEqual(log[-1][1], 10000)

    def test_ramps_down_immediately_and_stops_later(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=0, stop_delay_s=120))
        log = self.sim(c, 100, grid=-30000)
        self.assertEqual(log[-1][1], 30000)
        log = self.sim(c, 60, grid=-12000, start=110)         # Wolke: nur noch 12 kW
        self.assertEqual(log[-1][1], 12000)
        log = self.sim(c, 300, grid=-1000, start=180)         # fast nichts mehr
        stop = next(t for t, sp, _ in log if sp == 0)
        self.assertGreaterEqual(stop - 180, 120)
        self.assertEqual(log[0][1], 5000)                     # bis dahin läuft er auf Minimum weiter

    def test_no_car_means_zero(self):
        c = FastCharger(FastConfig())
        log = self.sim(c, 200, grid=-30000, car=False)
        self.assertTrue(all(sp == 0 for _, sp, _ in log))

    def test_failsafe(self):
        c = FastCharger(FastConfig(failsafe_s=60, battery_max_discharge_w=0))
        self.sim(c, 100, grid=-30000)
        r = c.step(200, None, 80, 0, 20000, True)
        self.assertIsNone(r.setpoint_w)
        r = c.step(300, None, 80, 0, 20000, True)
        self.assertEqual(r.setpoint_w, 0.0)

    def test_sign_conventions(self):
        c = FastCharger(FastConfig(grid_import_positive=False, battery_charge_positive=False, battery_max_discharge_w=0))
        # plus = Einspeisung, Batterie minus = laden (2 kW) -> 8 kW + 2 kW verfügbar
        self.assertEqual(c.available_w(8000, 80, -2000, 0), 10000)


CONF = {
    "interval": 10, "grid_power": "sensor.netz", "battery_soc": "sensor.batterie", "battery_power": "sensor.batterie_w",
    "fast_charger": {"power": "sensor.hyc_leistung", "car_connected": "binary_sensor.hyc_auto",
                     "max_w": 50000, "battery_max_discharge_w": 20000,
                     "setpoint": {"type": "modbus", "hub": "hyc", "address": 1234, "slave": 1, "scale": 100}},
}


class WrapperTests(unittest.TestCase):
    def hass(self, grid="-30000"):
        h = FakeHass()
        h.set("sensor.netz", grid, {"unit_of_measurement": "W"})
        h.set("sensor.batterie", "80")
        h.set("sensor.batterie_w", "0", {"unit_of_measurement": "W"})
        h.set("sensor.hyc_leistung", "0", {"unit_of_measurement": "kW"})
        h.set("binary_sensor.hyc_auto", "on")
        return h

    def test_modbus_setpoint_written(self):
        h = self.hass()
        rt = parse_config(CONF)
        for t in range(0, 120, 10):
            asyncio.run(run_tick(h, rt, t))
        writes = [(d, s, x) for d, s, x, _ in h.calls if d == "modbus"]
        self.assertTrue(writes)
        d, s, x = writes[0]
        self.assertEqual(s, "write_register")
        self.assertEqual((x["hub"], x["address"], x["slave"]), ("hyc", 1234, 1))
        self.assertEqual(x["value"], 100)                     # Start mit 10000 W / 100 (Skalierung)

    def test_number_setpoint_in_kw(self):
        conf = dict(CONF)
        conf["fast_charger"] = dict(CONF["fast_charger"], setpoint={"type": "number", "entity": "number.hyc_soll", "unit": "kW"})
        h = self.hass()
        h.set("number.hyc_soll", "0")
        rt = parse_config(conf)
        for t in range(0, 120, 10):
            asyncio.run(run_tick(h, rt, t))
        n = [x for d, s, x, _ in h.calls if d == "number"]
        self.assertTrue(n)
        self.assertEqual(n[0]["value"], 10.0)

    def test_bad_config(self):
        for bad in ({"fast_charger": {"power": "sensor.x"}},
                    {"fast_charger": {"power": "sensor.x", "setpoint": {"type": "modbus", "hub": "h"}}},
                    {"fast_charger": {"power": "sensor.x", "setpoint": {"type": "ftp"}}},
                    {"fast_charger": {"power": "sensor.x", "min_w": 60000, "max_w": 50000, "setpoint": {"type": "number", "entity": "number.x"}}}):
            conf = {"interval": 10, "grid_power": "sensor.netz", **bad}
            with self.assertRaises((ValueError, KeyError, TypeError)):
                parse_config(conf)

    def test_failed_call_does_not_crash(self):
        h = self.hass()
        h.fail = True
        rt = parse_config(CONF)
        for t in range(0, 120, 10):
            asyncio.run(run_tick(h, rt, t))


class RegisterTests(unittest.TestCase):
    def test_alpitronic_32bit_setpoint(self):
        conf = {"interval": 10, "grid_power": "sensor.netz", "battery_soc": "sensor.batterie", "battery_power": "sensor.batterie_w",
                "fast_charger": {"power": "sensor.hyc_leistung", "max_w": 50000, "battery_max_discharge_w": 20000,
                                 "setpoint": {"type": "modbus", "hub": "hyc", "address": 100, "slave": 1, "scale": 1, "words": 2}}}
        h = FakeHass()
        h.set("sensor.netz", "-30000", {"unit_of_measurement": "W"}); h.set("sensor.batterie", "80")
        h.set("sensor.batterie_w", "0", {"unit_of_measurement": "W"}); h.set("sensor.hyc_leistung", "0", {"unit_of_measurement": "W"})
        rt = parse_config(conf)
        for t in range(0, 120, 10):
            asyncio.run(run_tick(h, rt, t))
        w = [x for d, s, x, _ in h.calls if d == "modbus"]
        self.assertEqual(w[0]["address"], 100)
        self.assertEqual(w[0]["value"], [0, 10000])               # 10 kW beim Start
        self.assertTrue(all(isinstance(x["value"], list) and len(x["value"]) == 2 for x in w))

    def test_heliotherm_profile3(self):
        conf = {"interval": 10, "grid_power": "sensor.netz", "battery_soc": "sensor.batterie",
                "heatpump": {"modbus": {"hub": "heliotherm", "slave": 1, "power_w": 2500}}}
        h = FakeHass()
        h.set("sensor.netz", "-4000", {"unit_of_measurement": "W"}); h.set("sensor.batterie", "95")
        rt = parse_config(conf)
        for t in range(0, 400, 10):
            asyncio.run(run_tick(h, rt, t))
        w = [(x["address"], x["value"]) for d, s, x, _ in h.calls if d == "modbus"]
        self.assertEqual(w[:2], [(117, 1), (125, 2500)])


class LoadTests(unittest.TestCase):
    def test_house_load_throttles_charger(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=0))
        sp = 0.0
        for t in range(0, 200, 10):
            r = c.step(t, -30000 + sp, 80, 0, sp, True)
            if r.setpoint_w is not None: sp = r.setpoint_w
        self.assertEqual(sp, 30000)
        load = 12000                                         # Hausverbrauch steigt plötzlich
        r = c.step(210, -30000 + sp + load, 80, 0, sp, True)
        self.assertEqual(r.setpoint_w, 18000)                # sofort heruntergeregelt

    def test_main_limit_cuts_immediately(self):
        c = FastCharger(FastConfig(battery_max_discharge_w=25000, grid_import_limit_w=20000, main_limit_w=20000))
        sp = 0.0
        for t in range(0, 300, 10):
            r = c.step(t, 0 + sp - 0, 80, 0, sp, True)
            if r.setpoint_w is not None: sp = r.setpoint_w
        r = c.step(310, 26000, 80, 0, sp, True)              # 6 kW über der Grenze
        self.assertIsNotNone(r.setpoint_w)
        self.assertLessEqual(r.setpoint_w, sp - 6000)
        r = c.step(320, 60000, 80, 0, 5000, True)            # viel zu viel: aus
        self.assertEqual(r.setpoint_w, 0.0)


class GridTests(unittest.TestCase):
    def run_sim(self, cfg, grid_ok, solar=-6000, secs=400):
        c = FastCharger(cfg); sp = 0.0
        for t in range(0, secs, 10):
            r = c.step(t, solar + sp, 80, 0, sp, True, grid_ok)
            if r.setpoint_w is not None: sp = r.setpoint_w
        return sp

    def test_50kw_when_grid_allows(self):
        cfg = FastConfig(battery_max_discharge_w=0, grid_import_limit_w=50000, main_limit_w=80000)
        self.assertEqual(self.run_sim(cfg, True), 50000)

    def test_grid_switch_off_limits_to_solar(self):
        cfg = FastConfig(battery_max_discharge_w=0, grid_import_limit_w=50000, main_limit_w=80000)
        self.assertEqual(self.run_sim(cfg, False), 6000)

    def test_small_connection_caps_below_50kw(self):
        cfg = FastConfig(battery_max_discharge_w=0, grid_import_limit_w=50000, main_limit_w=30000)
        sp = self.run_sim(cfg, True)
        self.assertLessEqual(sp, 50000)
        self.assertLessEqual(sp - 6000, 30000)               # Netzbezug bleibt an der Grenze


if __name__ == "__main__":
    unittest.main()
