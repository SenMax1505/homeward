import asyncio, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from custom_components.homeward.access import parse_config
from custom_components.homeward.access.guests import Guests, AccessError

A, B, C, V = "aaaaaaaa-1", "bbbbbbbb-2", "cccccccc-3", "eeeeeeee-9"


def fake(fail=None, visitors=()):
    calls = []
    async def request(method, path, body):
        calls.append((method, path, body))
        if fail and fail in path and method != "DELETE":
            raise AccessError("nein")
        if path.endswith("/doors"):
            return [{"id": A, "name": "Gartentor"}, {"id": B, "name": "Balkontür"}, {"id": C, "name": "Wohnung 2"}]
        if method == "POST" and path.endswith("/visitors"):
            return {"id": V}
        if path.endswith("/credentials/pin_codes"):
            return "67203419"
        if method == "GET":
            return list(visitors)
        return None
    return request, calls


def run(c):
    return asyncio.run(c)


class GuestTests(unittest.TestCase):
    def g(self, **kw):
        req, calls = fake(**kw)
        return Guests(req, "Wohnung 1", ["Gartentor", "Balkontür"], 24, clock=lambda: 1000), calls

    def test_code_nur_fuer_gewaehlte_tueren_und_zeit(self):
        g, calls = self.g()
        r = run(g.create("Party", ["gartentor", "Balkontür"], 7))
        self.assertEqual((r["pin"], r["end"] - r["start"], r["doors"]), ("67203419", 7 * 3600, ["Gartentor", "Balkontür"]))
        body = next(b for m, p, b in calls if m == "POST" and p.endswith("/visitors"))
        self.assertEqual([x["id"] for x in body["resources"]], [A, B])
        self.assertEqual(body["remarks"], "homeward:Wohnung 1")

    def test_fremde_tuer_und_zu_lang_abgelehnt(self):
        g, calls = self.g()
        for args in (("x", ["Wohnung 2"], 2), ("x", ["Gartentor"], 25), ("x", [], 2), ("", ["Gartentor"], 2)):
            with self.assertRaises(AccessError):
                run(g.create(*args))
        self.assertFalse([c for c in calls if c[0] != "GET"])

    def test_bei_fehler_wird_der_gast_wieder_geloescht(self):
        g, calls = self.g(fail="pin_codes")
        with self.assertRaises(AccessError):
            run(g.create("Party", ["Gartentor"], 2))
        self.assertEqual(calls[-1][:2], ("DELETE", "/api/v1/developer/visitors/%s?is_force=true" % V))

    def test_nur_eigene_gaeste_loeschen(self):
        rows = [{"id": V, "first_name": "Ich", "remarks": "homeward:Wohnung 1"}, {"id": C, "first_name": "Andere", "remarks": "homeward:Wohnung 2"}]
        g, calls = self.g(visitors=rows)
        self.assertEqual([x["name"] for x in run(g.list())], ["Ich"])
        for bad in (C, "../doors", ""):
            with self.assertRaises(AccessError):
                run(g.revoke(bad))
        run(g.revoke(V))
        self.assertEqual(calls[-1][0], "DELETE")

    def test_einstellung(self):
        with self.assertRaises(ValueError):
            parse_config({"host": "https://x/", "token": "t", "owner": "o", "doors": ["a"]})
        with self.assertRaises(ValueError):
            parse_config({"host": "1.2.3.4", "token": "t", "owner": "o"})


if __name__ == "__main__":
    unittest.main()
