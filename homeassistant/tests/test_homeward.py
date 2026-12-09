import asyncio, os, sys, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
import custom_components.homeward as hw


class Fake(types.SimpleNamespace):
    pass


def make(name, ok=True, boom=False):
    seen = []
    async def async_setup(hass, config):
        seen.append(config)
        if boom:
            raise RuntimeError("kaputt")
        return ok
    return Fake(DOMAIN="homeward_" + name, async_setup=async_setup, seen=seen)


class Dispatch(unittest.TestCase):
    def run_it(self, conf, mods):
        async def load(k):
            return mods[k]
        return asyncio.run(hw.setup_sections(object(), conf, load))

    def test_nur_eingetragene_teile_mit_alter_config_form(self):
        mods = {k: make(k) for k in hw.SECTIONS}
        self.assertTrue(self.run_it({"doorbell": {"x": 1}, "energy": None}, mods))
        self.assertEqual(mods["doorbell"].seen, [{"homeward_doorbell": {"x": 1}}])
        self.assertEqual(mods["energy"].seen, [{"homeward_energy": {}}])
        self.assertEqual(mods["tv"].seen, [])

    def test_kaputter_teil_stoppt_andere_nicht(self):
        mods = {k: make(k) for k in hw.SECTIONS}; mods["tv"] = make("tv", boom=True)
        self.assertFalse(self.run_it({"tv": {}, "pool": {}}, mods))
        self.assertEqual(len(mods["pool"].seen), 1)

    def test_aufbau_fuer_hacs(self):
        root = os.path.join(os.path.dirname(__file__), "..", "..", "custom_components", "homeward")
        import json
        m = json.load(open(os.path.join(root, "manifest.json"), encoding="utf8"))
        for k in ("domain", "name", "version", "documentation", "issue_tracker", "codeowners", "requirements"):
            self.assertIn(k, m)
        self.assertEqual(m["domain"], "homeward")
        for s in hw.SECTIONS:
            self.assertTrue(os.path.isfile(os.path.join(root, s, "__init__.py")), s)
        self.assertEqual([d for d in os.listdir(os.path.join(root, "..")) if not d.startswith("__")], ["homeward"])

    def test_pakete_nutzen_neue_schluessel(self):
        pk = os.path.join(os.path.dirname(__file__), "..", "packages")
        for f in os.listdir(pk):
            for line in open(os.path.join(pk, f), encoding="utf8"):
                for old in ("homeward_doorbell:", "homeward_intercom:", "homeward_tv:", "homeward_bticino:", "homeward_energy:", "homeward_heating:", "homeward_pool:", "homeward_setup:"):
                    self.assertFalse(line.startswith(old), f + ": " + old)


if __name__ == "__main__":
    unittest.main()
