import asyncio, os, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.timers import tick
from custom_components.homeward.timers.clock import Clock
from fake_hass import FakeHass

NOW = datetime(2027, 3, 1, 7, 0)          # Montag
DEV = ["switch.kaffee", "valve.garten"]


class Timers(unittest.TestCase):
    def hass(self):
        h = FakeHass()
        for e in DEV:
            h.set(e, "off", {})
        return h

    def test_wochenplan_schaltet_ein_und_aus_auch_nach_neustart(self):
        c = Clock(DEV); c.save_plan("valve.garten", "07:00", 15, [0]); h = self.hass()
        asyncio.run(tick(h, c, NOW)); asyncio.run(tick(h, c, NOW + timedelta(seconds=20)))
        self.assertEqual(len(h.calls), 1)
        again = Clock(DEV, c.data())
        asyncio.run(tick(h, again, NOW + timedelta(minutes=16)))
        self.assertEqual(len(h.calls), 2)
        self.assertEqual(again.running, {})
        self.assertIn("close_valve", str(h.calls[-1]))

    def test_falscher_tag_und_nicht_verfuegbar(self):
        c = Clock(DEV); c.save_plan("switch.kaffee", "07:00", 5, [2]); h = self.hass()
        asyncio.run(tick(h, c, NOW)); self.assertEqual(h.calls, [])
        c.on_for("valve.garten", 1, NOW); h.set("valve.garten", "unavailable", {})
        asyncio.run(tick(h, c, NOW + timedelta(minutes=2)))
        self.assertIn("valve.garten", c.running)       # Ausschalten wird nachgeholt

    def test_grenzen(self):
        c = Clock(DEV)
        for job in (lambda: c.on_for("lock.tuer", 5, NOW), lambda: c.on_for("switch.kaffee", 0, NOW),
                    lambda: c.save_plan("switch.kaffee", "7 Uhr", 5), lambda: c.save_plan("switch.kaffee", "07:00", 5, [9]),
                    lambda: c.delete_plan(4), lambda: Clock(["lock.tuer"])):
            with self.assertRaises(ValueError):
                job()
        i = c.save_plan("switch.kaffee", "07:00", 5)
        c.save_plan("switch.kaffee", "08:00", 5, plan_id=i)
        self.assertEqual([p["start"] for p in c.plans], ["08:00"])
        c.delete_plan(i); self.assertEqual(c.plans, [])


if __name__ == "__main__":
    unittest.main()
