import asyncio, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.garden import Garden, parse_config, SENSOR
from fake_hass import FakeHass

CONF = {"rain": "binary_sensor.regen", "persons": "binary_sensor.person", "irrigation": "switch.wasser",
        "mowers": ["lawn_mower.a", "lawn_mower.b"]}


def setup(rain="off", person="off", water="off", mower="mowing", **extra):
    h = FakeHass()
    for e, s in (("binary_sensor.regen", rain), ("binary_sensor.person", person), ("switch.wasser", water),
                 ("lawn_mower.a", mower), ("lawn_mower.b", mower)):
        h.set(e, s)
    return h, Garden(parse_config({**CONF, **extra}))


def done(h):
    return [(c[0], c[1], c[2]["entity_id"]) for c in h.calls]


DOCK_ALL = [("lawn_mower", "dock", "lawn_mower.a"), ("lawn_mower", "dock", "lawn_mower.b")]


class GardenTests(unittest.TestCase):
    def test_nichts_zu_tun(self):
        h, g = setup()
        self.assertEqual(asyncio.run(g.tick(h, 0)), [])
        self.assertEqual(h.calls, [])

    def test_regen_stoppt_nur_das_wasser(self):
        h, g = setup(rain="on", water="on", mower="docked")
        asyncio.run(g.tick(h, 0))
        self.assertEqual(done(h), [("switch", "turn_off", "switch.wasser")])

    def test_person_stoppt_alles_und_wartet_nach(self):
        h, g = setup(person="on", water="on")
        asyncio.run(g.tick(h, 0))
        self.assertEqual(done(h), [("switch", "turn_off", "switch.wasser")] + DOCK_ALL)
        h.set("binary_sensor.person", "off")
        self.assertIn("Person im Garten", asyncio.run(g.tick(h, 300)))
        self.assertNotIn("Person im Garten", asyncio.run(g.tick(h, 900)))

    def test_bewaesserung_oder_blinde_kamera_holt_alle_roboter(self):
        for kw in ({"water": "on"}, {"person": "unavailable"}):
            h, g = setup(**kw)
            asyncio.run(g.tick(h, 0))
            self.assertEqual(done(h), DOCK_ALL)

    def test_ausgeschaltet_und_einstellung(self):
        h, g = setup(person="on", switch="input_boolean.g")
        h.set("input_boolean.g", "off")
        self.assertEqual(asyncio.run(g.tick(h, 0)), [])
        self.assertEqual((h.states.get(SENSOR).state, h.calls), ("off", []))
        for bad in ({}, {"mowers": "switch.x"}, {"irrigation": "light.x"}):
            with self.assertRaises(ValueError):
                parse_config(bad)


if __name__ == "__main__":
    unittest.main()
