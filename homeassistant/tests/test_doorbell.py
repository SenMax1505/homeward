"""Simulation: Haustür mit 4 Klingeltastern (je Wohnung), Gesichtsleser ohne eigene Klingel."""
import asyncio, os, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.doorbell import parse_config, on_bell, on_phone_action, sensor_id
from custom_components.homeward.doorbell.controller import DoorbellController, Door, Apartment
from fake_hass import FakeHass

CONF = {
    "tts": "tts.piper",
    "doors": [
        {"key": "haustuer", "name": "Haustür", "camera": "camera.haustuer", "unlock": "button.haustuer_unlock"},
        {"key": "tor", "name": "Einfahrt", "camera": "camera.einfahrt", "unlock": "button.tor_unlock"},
        {"key": "garten", "name": "Gartentür", "camera": "camera.garten", "unlock": "lock.gartentuer"},
    ],
    "apartments": [
        {"key": "keller", "name": "Kellerwohnung", "bell": "binary_sensor.klingel_keller", "door": "haustuer",
         "notify": ["notify.mobile_app_gast"], "speakers": ["media_player.homepod_keller"]},
        {"key": "stock1", "name": "Familie Muster", "bell": "binary_sensor.klingel_1", "door": "haustuer",
         "notify": ["notify.mobile_app_a", "notify.mobile_app_b"], "speakers": ["media_player.homepod_kueche", "media_player.homepod_wohnen"],
         "lights": ["light.flur"], "viewer": "switch.viewer_1"},
        {"key": "stock3", "name": "3. Stock", "bell": "binary_sensor.klingel_3", "door": "haustuer",
         "notify": ["notify.mobile_app_c"]},
    ],
}
T0 = datetime(2026, 12, 8, 18, 0)
run = lambda c: asyncio.run(c)


def calls(h, domain=None, service=None):
    return [c for c in h.calls if (domain is None or c[0] == domain) and (service is None or c[1] == service)]


class Doorbell(unittest.TestCase):
    def setUp(self):
        self.h = FakeHass()
        self.rt = parse_config(CONF)

    def test_only_right_apartment_rings(self):
        run(on_bell(self.h, self.rt, "binary_sensor.klingel_1", T0))
        notified = [c[1] for c in calls(self.h, "notify")]
        self.assertEqual(sorted(notified), ["mobile_app_a", "mobile_app_b"])     # nur Wohnung 1
        spk = [c[2]["media_player_entity_id"] for c in calls(self.h, "tts", "speak")]
        self.assertEqual(sorted(spk), ["media_player.homepod_kueche", "media_player.homepod_wohnen"])
        self.assertTrue(calls(self.h, "light", "turn_on"))
        self.assertEqual(calls(self.h, "homeassistant", "turn_on")[0][2]["entity_id"], "switch.viewer_1")
        self.assertEqual(self.h.states.get(sensor_id("stock1")).state, "off")      # Impuls für Apple Home/Homey vorbei
        self.assertIsNone(self.h.states.get(sensor_id("keller")))

    def test_notification_has_image_and_buttons(self):
        run(on_bell(self.h, self.rt, "binary_sensor.klingel_3", T0))
        n = calls(self.h, "notify")[0][2]
        self.assertEqual(n["data"]["image"], "/api/camera_proxy/camera.haustuer")
        titles = [a["title"] for a in n["data"]["actions"]]
        self.assertEqual(titles, ["Öffnen", "Nächste Tür"])
        self.assertIn("3. Stock", n["message"])

    def test_press_twice_only_once(self):
        run(on_bell(self.h, self.rt, "binary_sensor.klingel_1", T0))
        n1 = len(calls(self.h, "notify"))
        run(on_bell(self.h, self.rt, "binary_sensor.klingel_1", T0 + timedelta(seconds=3)))
        self.assertEqual(len(calls(self.h, "notify")), n1)
        run(on_bell(self.h, self.rt, "binary_sensor.klingel_1", T0 + timedelta(seconds=30)))
        self.assertEqual(len(calls(self.h, "notify")), 2 * n1)

    def test_open_button(self):
        run(on_phone_action(self.h, self.rt, "HOMEWARD_OPEN:haustuer:stock1"))
        self.assertEqual(calls(self.h, "button", "press")[0][2]["entity_id"], "button.haustuer_unlock")
        run(on_phone_action(self.h, self.rt, "HOMEWARD_OPEN:garten:stock1"))
        self.assertEqual(calls(self.h, "lock", "unlock")[0][2]["entity_id"], "lock.gartentuer")

    def test_next_door_cycles(self):
        run(on_phone_action(self.h, self.rt, "HOMEWARD_NEXT:haustuer:stock3"))
        n = calls(self.h, "notify")[-1][2]
        self.assertEqual(n["data"]["image"], "/api/camera_proxy/camera.einfahrt")
        self.assertTrue(n["data"]["actions"][0]["action"].startswith("HOMEWARD_OPEN:tor:"))
        run(on_phone_action(self.h, self.rt, "HOMEWARD_NEXT:garten:stock3"))
        self.assertEqual(calls(self.h, "notify")[-1][2]["data"]["image"], "/api/camera_proxy/camera.haustuer")

    def test_vision_text_in_announcement(self):
        conf = dict(CONF, vision={"entity": "ai_task.mac_mini"})
        rt = parse_config(conf)
        self.h.responses[("ai_task", "generate_data")] = {"data": "Eine ältere Frau."}
        run(on_bell(self.h, rt, "binary_sensor.klingel_keller", T0))
        msg = calls(self.h, "tts", "speak")[0][2]["message"]
        self.assertEqual(msg, "Eine ältere Frau klingelt bei Kellerwohnung an der Haustür.")
        att = calls(self.h, "ai_task")[0][2]["attachments"][0]["media_content_id"]
        self.assertEqual(att, "media-source://camera/camera.haustuer")

    def test_vision_failure_still_rings(self):
        rt = parse_config(dict(CONF, vision={"entity": "ai_task.mac_mini"}))
        self.h.responses[("ai_task", "generate_data")] = RuntimeError("Mac mini aus")
        run(on_bell(self.h, rt, "binary_sensor.klingel_keller", T0))
        self.assertIn("Es klingelt bei Kellerwohnung", calls(self.h, "tts", "speak")[0][2]["message"])

    def test_unknown_input_ignored(self):
        self.assertEqual(run(on_bell(self.h, self.rt, "binary_sensor.fremd", T0)), [])
        self.assertEqual(run(on_phone_action(self.h, self.rt, "HOMEWARD_OPEN:nix:stock1")), [])
        self.assertEqual(run(on_phone_action(self.h, self.rt, "Quatsch")), [])

    def test_routes_per_entrance(self):
        """Gartentor -> Haustür -> Wohnungstür; Garage -> Kellergarage -> Wohnungstür; Wohnungstür ohne Kamera."""
        conf = {
            "doors": [
                {"key": "gartentor", "name": "Gartentor", "camera": "camera.garten", "unlock": "button.gartentor"},
                {"key": "haustuer", "name": "Haustür", "camera": "camera.haustuer", "unlock": "button.haustuer"},
                {"key": "garagentor", "name": "Garagentor", "camera": "camera.garage", "unlock": "button.garagentor"},
                {"key": "kellergarage", "name": "Kellergaragentür", "camera": "camera.keller", "unlock": "button.kellergarage"},
                {"key": "wohnung2", "name": "Wohnungstür", "unlock": "lock.wohnung2"},
            ],
            "apartments": [{
                "key": "stock2", "name": "2. Stock", "notify": ["notify.mobile_app_x"],
                "bells": [
                    {"bell": "binary_sensor.klingel_garten_2", "door": "gartentor", "route": ["gartentor", "haustuer", "wohnung2"]},
                    {"bell": "binary_sensor.klingel_garage_2", "door": "garagentor", "route": ["garagentor", "kellergarage", "wohnung2"]},
                ]}],
        }
        rt = parse_config(conf)
        h = self.h
        run(on_bell(h, rt, "binary_sensor.klingel_garage_2", T0))
        first = calls(h, "notify")[-1][2]
        self.assertEqual(first["data"]["image"], "/api/camera_proxy/camera.garage")
        seq = []
        act = [a["action"] for a in first["data"]["actions"] if a["action"].startswith("HOMEWARD_NEXT")][0]
        for _ in range(3):
            run(on_phone_action(h, rt, act))
            n = calls(h, "notify")[-1][2]
            seq.append(n["title"])
            nxt = [a["action"] for a in n["data"]["actions"] if a["action"].startswith("HOMEWARD_NEXT")]
            act = nxt[0]
        self.assertEqual(seq, ["Kellergaragentür", "Wohnungstür", "Garagentor"])
        # Wohnungstür ohne Kamera: kein Bild, aber Öffnen über das Motorschloss
        run(on_phone_action(h, rt, "HOMEWARD_NEXT:kellergarage:stock2:1"))
        n = calls(h, "notify")[-1][2]
        self.assertNotIn("image", n["data"])
        self.assertIn("Öffnen", [a["title"] for a in n["data"]["actions"]])
        run(on_phone_action(h, rt, "HOMEWARD_OPEN:wohnung2:stock2:1"))
        self.assertEqual(calls(h, "lock", "unlock")[-1][2]["entity_id"], "lock.wohnung2")
        # anderer Eingang, anderer Weg
        run(on_bell(h, rt, "binary_sensor.klingel_garten_2", T0 + timedelta(minutes=1)))
        act = [a["action"] for a in calls(h, "notify")[-1][2]["data"]["actions"] if a["action"].startswith("HOMEWARD_NEXT")][0]
        run(on_phone_action(h, rt, act))
        self.assertEqual(calls(h, "notify")[-1][2]["title"], "Haustür")

    def test_known_person_by_name(self):
        from custom_components.homeward.doorbell import vision_request, clean_answer
        known = [{"name": "Frau Muster", "image": "media-source://media_source/local/homeward/muster.jpg"}]
        rt = parse_config(dict(CONF, vision={"entity": "ai_task.mac_mini", "known": known}))
        self.h.responses[("ai_task", "generate_data")] = {"data": "Das ist Frau Muster."}
        run(on_bell(self.h, rt, "binary_sensor.klingel_keller", T0))
        self.assertEqual(calls(self.h, "tts", "speak")[0][2]["message"], "Frau Muster klingelt bei Kellerwohnung an der Haustür.")
        req = calls(self.h, "ai_task")[0][2]
        self.assertEqual(len(req["attachments"]), 2)
        self.assertIn("Bild 2 zeigt Frau Muster", req["instructions"])
        text, att = vision_request({}, "camera.x")
        self.assertEqual(len(att), 1)
        self.assertIsNone(clean_answer("Niemand", ["Frau Muster"]))
        self.assertIsNone(clean_answer("x" * 80, []))
        self.assertEqual(clean_answer("Ein Paketbote.", ["Frau Muster"]), "Ein Paketbote")

    def test_tv_on_when_off_then_off_again(self):
        from custom_components.homeward.doorbell import tv_show
        h = self.h
        h.set("media_player.tv", "off")
        async def no_sleep(s): h.set("media_player.tv", "on", {"source": "Apple TV"})
        r = run(tv_show(h, "media_player.tv", {"source": "Apple TV", "off_after": 90}, sleep=no_sleep))
        self.assertEqual(r, "aus")
        self.assertEqual([c[1] for c in calls(h, "media_player")], ["turn_on", "select_source", "turn_off"])

    def test_tv_running_not_interrupted(self):
        from custom_components.homeward.doorbell import tv_show
        h = self.h
        h.set("media_player.tv", "on", {"source": "TV"})
        self.assertEqual(run(tv_show(h, "media_player.tv", {})), "laeuft")
        self.assertEqual(calls(h, "media_player"), [])

    def test_tv_stays_on_if_someone_switched(self):
        from custom_components.homeward.doorbell import tv_show
        h = self.h
        h.set("media_player.tv", "off")
        async def sw(s): h.set("media_player.tv", "on", {"source": "TV"})
        self.assertEqual(run(tv_show(h, "media_player.tv", {}, sleep=sw)), "umgeschaltet")
        self.assertNotIn("turn_off", [c[1] for c in calls(h, "media_player")])

    def test_bell_triggers_tv(self):
        conf = dict(CONF); conf["apartments"] = [dict(CONF["apartments"][1], tv={"entity": "media_player.tv"})]
        rt = parse_config(conf)
        acts = rt["ctl"].bell_pressed("binary_sensor.klingel_1", T0)
        self.assertIn("tv", [a.kind for a in acts])

    def test_bad_route(self):
        with self.assertRaises(ValueError):
            parse_config({"doors": CONF["doors"], "apartments": [{"key": "a", "name": "A", "bells": [
                {"bell": "binary_sensor.x", "door": "haustuer", "route": ["haustuer", "gibtsnicht"]}]}]})
        with self.assertRaises(ValueError):
            parse_config({"doors": CONF["doors"], "apartments": [{"key": "a", "name": "A"}]})

    def test_bad_config(self):
        with self.assertRaises(ValueError):
            DoorbellController([Door("a", "A", "camera.a", "button.a")], [Apartment("x", "X", "binary_sensor.x", "gibtsnicht")])
        with self.assertRaises(ValueError):
            parse_config({"doors": CONF["doors"], "apartments": []})


if __name__ == "__main__":
    unittest.main()
