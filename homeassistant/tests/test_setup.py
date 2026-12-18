import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from custom_components.homeward.setup import classify, knx_ets, unifi, scan
import custom_components.homeward.setup as hs


def E(eid, platform="knx", dc="", name="", disabled=False):
    return {"entity_id": eid, "platform": platform, "device_class": dc, "name": name or eid, "disabled": disabled}


class Classify(unittest.TestCase):
    def test_gruppen(self):
        ents = [E("light.a"), E("cover.b", dc="shutter"), E("cover.garage", dc="garage"), E("climate.k"), E("lock.t"),
                E("binary_sensor.rauch", dc="smoke"), E("binary_sensor.egal", dc="battery_charging"), E("camera.c", "unifiprotect"),
                E("sensor.temp", dc="temperature"), E("sensor.watt", dc="power"), E("switch.s"), E("media_player.tv"),
                E("light.off", disabled=True), E("light.hw", platform="homeward_doorbell"), E("vacuum.x")]
        s = classify.sort_entities(ents)
        self.assertEqual(s["licht"], ["light.a"])
        self.assertEqual(s["rolllaeden"], ["cover.b"])
        self.assertIn("cover.garage", s["tueren"]); self.assertIn("lock.t", s["tueren"])
        self.assertEqual(s["sicherheit"], ["binary_sensor.rauch"])
        self.assertEqual(s["sensoren"], ["sensor.temp"])
        self.assertNotIn("light.off", sum(s.values(), []))
        self.assertNotIn("light.hw", sum(s.values(), []))
        self.assertNotIn("vacuum.x", sum(s.values(), []))

    def test_bridges_teilen_bei_vielen(self):
        ids = {"licht": ["light.l%03d" % i for i in range(300)], "heizung": ["climate.h1"]}
        b = classify.plan_bridges(ids, 140)
        names = [x["name"] for x in b]
        self.assertEqual(names, ["Homeward Licht 1", "Homeward Licht 2", "Homeward Licht 3", "Homeward Heizung"])
        self.assertTrue(all(len(x["entities"]) <= 140 for x in b))
        self.assertEqual(len({x["port"] for x in b}), 4)
        self.assertEqual(sum(len(x["entities"]) for x in b if x["category"] == "licht"), 300)
        with self.assertRaises(ValueError):
            classify.plan_bridges(ids, 150)

    def test_yaml(self):
        y = classify.render_homekit_yaml(classify.plan_bridges({"licht": ["light.a"]}))
        self.assertIn('name: "Homeward Licht"', y); self.assertIn("- light.a", y); self.assertIn("port: 21200", y)


ETS = """Group name;Address;Central;Unfiltered;Description;DatapointType;Security
"Licht";"1/-/-";"";"";"";"";"Auto"
"Wohnzimmer Decke Schalten";"1/1/1";"";"";"";"DPST-1-1";"Auto"
"Wohnzimmer Decke Status";"1/1/2";"";"";"";"DPST-1-1";"Auto"
"Wohnzimmer Decke Dimmen";"1/1/3";"";"";"";"DPST-3-7";"Auto"
"Wohnzimmer Decke Helligkeit";"1/1/4";"";"";"";"DPST-5-1";"Auto"
"Wohnzimmer Decke Helligkeit Status";"1/1/5";"";"";"";"DPST-5-1";"Auto"
"Küche Rollladen Auf/Ab";"2/1/1";"";"";"";"DPST-1-8";"Auto"
"Küche Rollladen Stopp";"2/1/2";"";"";"";"DPST-1-10";"Auto"
"Küche Rollladen Position";"2/1/3";"";"";"";"DPST-5-1";"Auto"
"Küche Rollladen Position Status";"2/1/4";"";"";"";"DPST-5-1";"Auto"
"Bad Steckdose Schalten";"1/2/1";"";"";"";"DPST-1-1";"Auto"
"Gang Wandleuchte Schalten";"1/2/2";"";"";"";"DPST-1-1";"Auto"
"Bad Temperatur";"3/1/1";"";"";"";"DPST-9-1";"Auto"
"Irgendwas Komisches";"9/9/9";"";"";"";"";"Auto"
"""


class Knx(unittest.TestCase):
    def test_import(self):
        r = scan.build_knx(ETS)
        d = r["result"]["devices"]
        self.assertEqual(len(d["light"]), 2)  # Decke (dimmbar) + Wandleuchte (Name)
        dim = [x for x in d["light"] if x["name"] == "Wohnzimmer Decke"][0]
        self.assertEqual(dim["address"], "1/1/1"); self.assertEqual(dim["state_address"], "1/1/2")
        self.assertEqual(dim["brightness_address"], "1/1/4"); self.assertEqual(dim["brightness_state_address"], "1/1/5")
        cov = d["cover"][0]
        self.assertEqual((cov["name"], cov["move_long_address"], cov["stop_address"], cov["position_address"], cov["position_state_address"]),
                         ("Küche Rollladen", "2/1/1", "2/1/2", "2/1/3", "2/1/4"))
        self.assertEqual([x["name"] for x in d["switch"]], ["Bad Steckdose"])
        self.assertEqual(d["sensor"][0]["state_address"], "3/1/1")
        self.assertEqual([u["name"] for u in r["result"]["unclear"]], ["Irgendwas Komisches"])
        y = r["files"]["homeward_knx.yaml"]
        self.assertIn("knx:", y); self.assertIn('state_address: "1/1/2"', y)

    def test_falscher_export(self):
        with self.assertRaises(ValueError):
            knx_ets.parse_ets_csv("a;b\n1;2\n")

    def test_komma_und_bom(self):
        t = "\ufeffGroup name,Address,DatapointType\nFlur Licht Schalten,1/1/1,DPST-1-1\n"
        self.assertEqual(len(scan.build_knx(t)["result"]["devices"]["light"]), 1)


class Unifi(unittest.TestCase):
    ENTS = [E("camera.haustuer_kamera", "unifiprotect", name="Haustür Kamera"), E("camera.einfahrt", "unifiprotect", name="Einfahrt"),
            E("lock.haustuer", "unifi_access", name="Haustür Schloss"), E("button.tor_unlock", "unifiprotect", name="Einfahrt Tor Unlock"),
            E("lock.wohnung", "unifi_access", name="Wohnungstür 1 Schloss"), E("sensor.x", "unifi")]

    def test_erkennen(self):
        u = unifi.detect(self.ENTS)
        self.assertEqual(u["found"]["unifiprotect"], 3); self.assertEqual(u["missing"], [])
        self.assertEqual(unifi.detect([])["missing"], ["unifi", "unifiprotect", "unifi_access"])

    def test_tueren(self):
        d = {x["key"]: x for x in unifi.suggest_doors(self.ENTS)}
        self.assertEqual(d["haustuer_schloss"]["camera"], "camera.haustuer_kamera")
        self.assertEqual(d["einfahrt_tor_unlock"]["camera"], "camera.einfahrt")
        self.assertNotIn("camera", d["wohnungstuer_1_schloss"])  # Wohnungstür ohne Kamera
        self.assertIn("unlock: lock.haustuer", unifi.render_doors_yaml(list(d.values())))


class Gesamt(unittest.TestCase):
    def test_scan_dateien_und_bericht(self):
        r = scan.build_scan(Unifi.ENTS + [E("light.a")])
        self.assertIn("homeward_bridges.yaml", r["files"]); self.assertIn("homeward_tueren_vorschlag.yaml", r["files"])
        self.assertIn("Apple-Bridges geplant", r["report"])
        r2 = scan.build_scan([E("light.a")])
        self.assertNotIn("homeward_tueren_vorschlag.yaml", r2["files"])
        self.assertIn("UniFi Protect", r2["report"])

    def test_schreiben_und_seite(self):
        with tempfile.TemporaryDirectory() as d:
            p = hs.write_files(d, {"a.yaml": "x: 1\n"})
            self.assertTrue(p[0].endswith(os.path.join("homeward", "a.yaml")))
            os.makedirs(os.path.join(d, "packages"))
            self.assertTrue(hs.write_files(d, {"b.yaml": "y"})[0].endswith(os.path.join("packages", "b.yaml")))
        key = "a" * 16
        self.assertTrue(hs.secret_ok(key, key))
        for bad in (("", ""), (key, None), (key, "b" * 16), ("kurz", "kurz")):
            self.assertFalse(hs.secret_ok(*bad))
        h = hs.page_html({"report": "<b>"}, "http://ha.local:8123")
        self.assertIn("&lt;b&gt;", h); self.assertNotIn("<b>", h.split("<pre")[1].split("</pre>")[0])
        self.assertNotIn("token", h.lower().replace("zugriffstoken", "").replace("zugriffsschlüssel", ""))


if __name__ == "__main__":
    unittest.main()
