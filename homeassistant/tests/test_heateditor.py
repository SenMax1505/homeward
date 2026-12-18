import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.heatplans.editor import Editor
from test_heatplans import CONF


class EditorTests(unittest.TestCase):
    def test_zimmer_aendern_und_neuer_plan(self):
        e = Editor(CONF, selection={"wohnen": "normal"})
        e.new_plan("wohnen", "Gemütlich Abend", "normal")
        e.set_room("wohnen", "gemuetlich_abend", "wz", [["18:00", 23]])
        plans = e.view()["areas"]["wohnen"]["plans"]
        self.assertEqual(plans["gemuetlich_abend"]["wz"]["werktag"], [["18:00", 23.0]])
        self.assertEqual(plans["gemuetlich_abend"]["ku"], plans["normal"]["ku"])
        self.assertEqual(e.scheduler.selection["wohnen"], "normal")
        again = Editor(CONF, e.changes, e.scheduler.selection)
        self.assertEqual(again.view(), e.view())

    def test_fehler_aendert_nichts(self):
        e = Editor(CONF)
        before = e.view()
        for job in (lambda: e.set_room("wohnen", "normal", "wz", [["25:00", 20]]),
                    lambda: e.set_room("wohnen", "normal", "wz", [["07:00", 99]]),
                    lambda: e.set_room("wohnen", "normal", "bad", [["07:00", 20]]),
                    lambda: e.new_plan("wohnen", "aus", "normal"),
                    lambda: e.new_plan("wohnen", "warm", "normal"),
                    lambda: e.delete_plan("wohnen", "normal"),
                    lambda: e.delete_plan("wohnen", "warm")):
            with self.assertRaises(ValueError):
                job()
        self.assertEqual(e.view(), before)
        self.assertEqual(e.changes, {})

    def test_loeschen(self):
        e = Editor(CONF)
        e.new_plan("wohnen", "test", "normal"); e.scheduler.select("wohnen", "test")
        e.delete_plan("wohnen", "test")
        self.assertEqual(e.scheduler.selection["wohnen"], "aus")


if __name__ == "__main__":
    unittest.main()
