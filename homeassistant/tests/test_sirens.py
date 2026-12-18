import asyncio, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from types import SimpleNamespace as S
from custom_components.homeward.sirens import HouseAlarm
from fake_hass import FakeHass


def bs(cls, state="on", name="binary_sensor.x"):
    return S(entity_id=name, state=state, attributes={"device_class": cls})


class Sirens(unittest.TestCase):
    def alarm(self):
        return HouseAlarm({"sirens": ["siren.a", "switch.b"], "lights": ["light.flur"]})

    def test_welche_arten_alarmieren(self):
        a = self.alarm()
        for cls in ("smoke", "gas", "carbon_monoxide", "tamper"):
            self.assertTrue(a.causes([bs(cls)]), cls)
        for cls in ("moisture", "window", "motion"):
            self.assertFalse(a.causes([bs(cls)]), cls)          # Wasser und offene Fenster nicht
        self.assertTrue(a.causes([S(entity_id="alarm_control_panel.h", state="triggered", attributes={})]))
        self.assertFalse(a.causes([bs("smoke", "unavailable")]))

    def test_an_blinken_stumm_und_licht_zurueck(self):
        a, h = self.alarm(), FakeHass()
        h.set("light.flur", "off", {})
        run = lambda c: asyncio.run(a.step(h, set(c)))
        run(["rauch"]); run(["rauch"])
        self.assertEqual(sum("siren.a" in str(c) for c in h.calls), 1)
        self.assertTrue(a.active)
        a.silenced = {"rauch"}; asyncio.run(a.stop(h))
        n = len(h.calls); run(["rauch"]); self.assertEqual(len(h.calls), n)   # bleibt still
        run(["rauch", "gas"]); self.assertTrue(a.active)                     # neue Ursache
        run([]); self.assertFalse(a.active)
        self.assertIn("turn_off", str(h.calls[-1]))                          # Licht war aus

    def test_einstellung(self):
        for bad in ({}, {"sirens": ["lock.tuer"]}, {"lights": ["switch.a"]}):
            with self.assertRaises(ValueError):
                HouseAlarm(bad)


if __name__ == "__main__":
    unittest.main()
