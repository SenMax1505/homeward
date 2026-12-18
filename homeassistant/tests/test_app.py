import os, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class App(unittest.TestCase):
    def test_seiten_wie_in_homey(self):
        for name in ("heat_plans", "timers", "share", "access_log"):
            with open(os.path.join(ROOT, "homey-app", "widgets", name, "public", "index.html"), encoding="utf8") as a:
                with open(os.path.join(ROOT, "custom_components", "homeward", "app", "www", name, "index.html"), encoding="utf8") as b:
                    self.assertEqual(a.read(), b.read(), name)


if __name__ == "__main__":
    unittest.main()
