import asyncio, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.heatplans import apply, parse_config, Scheduler
from fake_hass import FakeHass

CONF = {"areas": {
    "wohnen": {"rooms": {"wz": "climate.wz", "ku": "climate.ku"}, "plans": {
        "normal": {"alle": [["06:00", 21], ["22:00", 18]]},
        "warm": {"based_on": "normal", "wz": [["06:00", 23]]}}},
    "schlafen": {"rooms": {"sz": "climate.sz"}, "plans": {
        "normal": {"sz": {"werktag": [["06:00", 19]], "wochenende": [["09:00", 20], ["23:00", 16]]}}}}},
    "combinations": {"winter": {"wohnen": "warm", "schlafen": "normal"}}}


def m(h, mm=0):
    return h * 60 + mm


class Plans(unittest.TestCase):
    def s(self):
        return Scheduler(parse_config(CONF))

    def test_ohne_auswahl_nichts(self):
        self.assertEqual(self.s().due(m(7), False), {})

    def test_aufbauender_plan_aendert_nur_ein_zimmer(self):
        s = self.s(); s.select("wohnen", "warm")
        self.assertEqual(s.due(m(7), False), {"climate.wz": 23, "climate.ku": 21})
        s.select("wohnen", "normal")
        self.assertEqual(s.due(m(7), False), {"climate.wz": 21, "climate.ku": 21})

    def test_bereiche_kombinieren_und_wochenende(self):
        s = self.s(); s.combine("winter")
        self.assertEqual(s.due(m(10), True)["climate.sz"], 20)
        self.assertEqual(s.due(m(5), True)["climate.sz"], 16)     # vor der ersten Zeit: letzte vom Vortag
        self.assertEqual(s.due(m(10), False)["climate.sz"], 19)

    def test_handverstellung_bleibt_bis_zur_naechsten_zeit(self):
        s = self.s(); s.select("wohnen", "normal")
        h = FakeHass()
        for e in ("climate.wz", "climate.ku"):
            h.set(e, "heat", {"temperature": 20})
        asyncio.run(apply(h, s, m(7), False))
        self.assertEqual(len(h.calls), 2)
        asyncio.run(apply(h, s, m(8), False))
        self.assertEqual(len(h.calls), 2)                        # nichts überschrieben
        asyncio.run(apply(h, s, m(22), False))
        self.assertEqual(len(h.calls), 4)
        self.assertEqual(h.states.get("sensor.homeward_heizplan_wohnen").state, "normal")

    def test_gespeicherte_auswahl_und_fehler(self):
        self.assertEqual(Scheduler(parse_config(CONF), {"wohnen": "warm", "keller": "x"}).selection, {"wohnen": "warm", "schlafen": "aus"})
        with self.assertRaises(ValueError):
            self.s().select("wohnen", "gibtsnicht")
        for bad in ({}, {"areas": {"a": {"rooms": {"r": "light.x"}, "plans": {"p": {"alle": [["06:00", 20]]}}}}},
                    {"areas": {"a": {"rooms": {"r": "climate.x"}, "plans": {"p": {"based_on": "p"}}}}},
                    {"areas": {"a": {"rooms": {"r": "climate.x"}, "plans": {"p": {"alle": [["25:00", 20]]}}}}}):
            with self.assertRaises(ValueError):
                parse_config(bad)


if __name__ == "__main__":
    unittest.main()
