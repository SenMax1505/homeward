import os, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class App(unittest.TestCase):
    def test_seiten_wie_in_homey(self):
        for name in ("share",):
            with open(os.path.join(ROOT, "homey-app", "widgets", name, "public", "index.html"), encoding="utf8") as a:
                with open(os.path.join(ROOT, "custom_components", "homeward", "app", "www", name, "index.html"), encoding="utf8") as b:
                    self.assertEqual(a.read(), b.read(), name)

    def test_aktionsbeschreibungen_sind_gueltiges_yaml(self):
        import re
        with open(os.path.join(ROOT, "custom_components", "homeward", "services.yaml"), encoding="utf8") as f:
            for line in f:
                self.assertNotRegex(line, r"^(off|on|yes|no):")
                m = re.match(r"\s+(?:name|description): (.*)", line)
                if m:
                    self.assertTrue(m.group(1).startswith('"'), line)


if __name__ == "__main__":
    unittest.main()
