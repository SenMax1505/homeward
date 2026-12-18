import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from custom_components.homeward.share import allowed, new_labels, systems_of


class Share(unittest.TestCase):
    def test_schloss_und_alarm_nie(self):
        self.assertTrue(allowed("light.flur"))
        for e in ("lock.tuer", "alarm_control_panel.haus", "siren.a"):
            self.assertFalse(allowed(e))

    def test_etiketten(self):
        labels = new_labels({"wichtig", "homeward_apple"}, ["google", "smartthings"])
        self.assertEqual(labels, {"wichtig", "homeward_google", "homeward_smartthings"})
        self.assertEqual(systems_of(labels), ["google", "smartthings"])
        with self.assertRaises(ValueError):
            new_labels(set(), ["alexa_x"])


if __name__ == "__main__":
    unittest.main()
