"""Simulation Homeward BTicino: Anmeldung, Zuhause, Klingeln per Push, Tür öffnen, Treppenlicht."""
import asyncio, json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.bticino import BticinoCloud, handle_push, parse_config, SENSOR
from custom_components.homeward.bticino.cloud import (CallDedup, Token, parse_push, parse_homes, setstate_body,
                                                      token_form, subscribe_message)
from fake_hass import FakeHass

run = lambda c: asyncio.run(c)
CONF = {"username": "a@b.c", "password": "pw", "client_id": "cid", "client_secret": "sec", "home": "Mein Haus"}
HOMES = {"body": {"homes": [{"id": "H1", "name": "Mein Haus", "modules": [
    {"id": "00:03:50:aa", "name": "Classe 300X", "type": "BNC3"},
    {"id": "EU1", "name": "Sfera Haustür", "type": "BNEU", "bridge": "00:03:50:aa"},
    {"id": "DL1", "name": "Haustür", "type": "BNDL", "bridge": "00:03:50:aa"},
    {"id": "DL2", "name": "Gartentor", "type": "BNDL", "bridge": "00:03:50:aa"},
    {"id": "SL1", "name": "Treppenlicht", "type": "BNSL", "bridge": "00:03:50:aa"}]}]}}
INCOMING = json.dumps({"type": "Websocket", "push_type": "BNC1-incoming_call", "category": "incoming_call",
                       "extra_params": {"event_type": "incoming_call", "home_id": "H1", "session_id": "S1",
                                        "snapshot_url": "https://example.invalid/snap.jpg"}})
RTC = json.dumps({"type": "Websocket", "push_type": "BNC1-rtc", "extra_params": {"session_id": "S1", "home_id": "H1",
                  "data": {"type": "offer", "session_description": {"type": "call", "sdp": "v=0", "module_id": "EU1"}}}})


class Resp:
    def __init__(self, status, data): self.status, self.data = status, data
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def json(self): return self.data


class Http:
    def __init__(self, fail_refresh=False): self.posts, self.fail_refresh, self.n = [], fail_refresh, 0
    def post(self, url, data=None, json=None, headers=None):
        self.posts.append((url, data, json, headers))
        if url.endswith("/oauth2/token"):
            if data.get("grant_type") == "refresh_token" and self.fail_refresh:
                return Resp(400, {"error": "invalid_grant"})
            self.n += 1
            return Resp(200, {"access_token": f"A{self.n}", "refresh_token": "R", "expires_in": 3600})
        if url.endswith("/api/homesdata"):
            return Resp(200, HOMES)
        return Resp(200, {"status": "ok"})


class Cloud(unittest.TestCase):
    def test_token_form(self):
        f = token_form(CONF, None)
        self.assertEqual((f["grant_type"], f["scope"]), ("password", "security_scopes"))
        self.assertEqual(token_form(CONF, Token("a", "R", 0))["grant_type"], "refresh_token")
        with self.assertRaises(ValueError):
            parse_config(dict(CONF, client_secret=""))

    def test_homes_and_state(self):
        home = parse_homes(HOMES)[0]
        self.assertEqual([m.name for m in home.by_type("BNDL")], ["Haustür", "Gartentor"])
        body = setstate_body(home, home.find("gartentor", "BNDL"), {"lock": False})
        m = body["home"]["modules"][0]
        self.assertEqual((m["id"], m["bridge"], m["lock"]), ("DL2", "00:03:50:aa", False))
        self.assertIn('"action": "Subscribe"', subscribe_message(Token("T", "", 0)))

    def test_unlock_and_light(self):
        http = Http()
        c = BticinoCloud(http, CONF)
        run(c.unlock("Gartentor")); run(c.stair_light())
        bodies = [p[2] for p in http.posts if p[0].endswith("/setstate")]
        self.assertEqual(bodies[0]["home"]["modules"][0]["id"], "DL2")
        self.assertEqual(bodies[1]["home"]["modules"][0], {"id": "SL1", "on": True, "bridge": "00:03:50:aa"})
        self.assertEqual(sum(1 for p in http.posts if p[0].endswith("/oauth2/token")), 1)   # Token wird wiederverwendet
        with self.assertRaises(RuntimeError):
            run(c.unlock("Gibtsnicht"))

    def test_refresh_falls_back_to_login(self):
        http = Http(fail_refresh=True)
        c = BticinoCloud(http, CONF)
        c.token = Token("alt", "R", 0)          # abgelaufen
        run(c.unlock())
        grants = [p[1]["grant_type"] for p in http.posts if p[0].endswith("/oauth2/token")]
        self.assertEqual(grants, ["refresh_token", "password"])


class Push(unittest.TestCase):
    def test_parse(self):
        c = parse_push(INCOMING)
        self.assertEqual((c.session_id, c.snapshot_url), ("S1", "https://example.invalid/snap.jpg"))
        self.assertEqual(parse_push(RTC).unit_id, "EU1")
        self.assertIsNone(parse_push('{"push_type": "BNC1-connection"}'))
        self.assertIsNone(parse_push("kein json"))

    def test_ring_once_per_session(self):
        h = FakeHass(); d = CallDedup()
        self.assertTrue(run(handle_push(h, INCOMING, d, now=100)))
        self.assertFalse(run(handle_push(h, RTC, d, now=101)))           # gleiche Klingel, andere Nachricht
        self.assertFalse(run(handle_push(h, INCOMING, d, now=102)))
        st = h.states.get(SENSOR)
        self.assertEqual(st.state, "off")
        self.assertEqual(st.attributes["snapshot_url"], "https://example.invalid/snap.jpg")
        nxt = INCOMING.replace('"S1"', '"S2"')
        self.assertTrue(run(handle_push(h, nxt, d, now=200)))             # neues Klingeln


if __name__ == "__main__":
    unittest.main()
