import asyncio, os, sys, unittest
from datetime import datetime, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.pool import parse_config, run_tick
from custom_components.homeward.pool.controller import PoolConfig, PoolController, PoolInputs
from fake_hass import FakeHass

def d(h, m=0, day=7): return datetime(2026, 12, day, h, m)
def kinds(r): return [(a.kind, a.value) for a in r.actions]

class T(unittest.TestCase):
    def test_frost(self):
        c = PoolController(PoolConfig())
        self.assertEqual(kinds(c.step(d(3), PoolInputs(outside_temp=-2, pump_on=False))), [("pump_on", None)])
        self.assertEqual(kinds(c.step(d(10), PoolInputs(outside_temp=6, surplus_w=0, pump_on=True))), [("pump_off", None)])
    def test_solar_pump_and_heat(self):
        c = PoolController(PoolConfig())
        r = c.step(d(12), PoolInputs(surplus_w=4000, water_temp=24, pump_on=False))
        self.assertEqual(kinds(r), [("pump_on", None), ("heat_on", None)])
        r = c.step(d(12, 5), PoolInputs(surplus_w=500, water_temp=24, pump_on=True))
        self.assertEqual(kinds(r), [("pump_off", None), ("heat_off", None)])
    def test_no_heat_when_warm(self):
        c = PoolController(PoolConfig(target_temp=28))
        r = c.step(d(12), PoolInputs(surplus_w=5000, water_temp=29, pump_on=False))
        self.assertEqual(kinds(r), [("pump_on", None)])
    def test_evening_catch_up(self):
        c = PoolController(PoolConfig(min_run_hours=6))
        self.assertEqual(kinds(c.step(d(19), PoolInputs(surplus_w=0, pump_on=False))), [])
        self.assertEqual(kinds(c.step(d(20), PoolInputs(surplus_w=0, pump_on=False))), [("pump_on", None)])
    def test_run_hours_stop_catch_up(self):
        c = PoolController(PoolConfig(min_run_hours=0.01, deadline=time(0, 0)))
        c.step(d(10), PoolInputs(surplus_w=2000, pump_on=True))
        for m in range(1, 5):
            c.step(d(10, m), PoolInputs(surplus_w=2000, pump_on=True))
        r = c.step(d(10, 6), PoolInputs(surplus_w=0, pump_on=True))
        self.assertEqual(kinds(r), [("pump_off", None)])
    def test_floor_times_once(self):
        c = PoolController(PoolConfig(min_run_hours=0))
        r = c.step(d(22), PoolInputs(pump_on=False))
        self.assertEqual(kinds(r), [("light_off", None), ("floor", 100)])
        self.assertEqual(kinds(c.step(d(22), PoolInputs(pump_on=False))), [])
        self.assertEqual(kinds(c.step(d(9, 0, 8), PoolInputs(pump_on=False))), [("floor", 0)])
    def test_floor_waits_for_swimmers(self):
        c = PoolController(PoolConfig(min_run_hours=0))
        self.assertEqual(kinds(c.step(d(22), PoolInputs(swimming=True))), [])
    def test_wrapper(self):
        for bad in (None, {}, {"pump": "switch.p", "interval": 1}, {"pump": "switch.p", "floor": {"close_at": "22:00"}},
                    {"pump": "switch.p", "floor": {"entity": "cover.x", "close_at": "22:00", "closed_position": 200}}):
            with self.assertRaises((ValueError, KeyError, TypeError)): parse_config(bad)
        conf = {"pump": "switch.pumpe", "heating": "switch.heiz", "light": "light.l", "surplus": "sensor.s", "swimming": "input_boolean.s",
                "floor": {"entity": "cover.boden", "close_at": "22:00"}}
        h = FakeHass(); h.set("switch.pumpe", "off"); h.set("switch.heiz", "off"); h.set("light.l", "on")
        h.set("sensor.s", "4000"); h.set("input_boolean.s", "off"); h.set("cover.boden", "open", {"current_position": 0})
        rt = parse_config(conf)
        asyncio.run(run_tick(h, rt, d(12)))
        asyncio.run(run_tick(h, rt, d(22)))
        calls = [(a, b) for a, b, _, _ in h.calls]
        self.assertIn(("switch", "turn_on"), calls); self.assertIn(("light", "turn_off"), calls)
        self.assertIn(("cover", "set_cover_position"), calls)
        h2 = FakeHass(fail=True); h2.set("switch.pumpe", "off"); h2.set("input_boolean.s", "off"); h2.set("sensor.s", "4000")
        asyncio.run(run_tick(h2, parse_config(conf), d(12)))
if __name__ == "__main__": unittest.main()
