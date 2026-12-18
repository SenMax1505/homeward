import asyncio, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from custom_components.homeward.access.people import People, AccessError

DOOR, OTHERDOOR = "aaaaaaaa-1", "cccccccc-3"
MINE, THEIRS, NEW, POL = "11111111-1", "22222222-2", "33333333-3", "44444444-4"


def fake():
    calls = []
    def hit(actor, door, result="ACCESS"):
        return {"@timestamp": "2027-01-01T10:00:00Z", "_source": {"actor": {"id": actor, "display_name": "Geheimer Name"},
                "event": {"result": result}, "target": [{"type": "door", "id": door}]}}
    async def request(method, path, body):
        calls.append((method, path, body))
        if path.endswith("/doors"):
            return [{"id": DOOR, "name": "Gartentor"}, {"id": OTHERDOOR, "name": "Wohnung 2"}]
        if method == "GET" and "/users" in path:
            return [{"id": MINE, "first_name": "Mama", "last_name": "X", "employee_number": "hw:Wohnung 1:ab"},
                    {"id": THEIRS, "first_name": "Fremd", "last_name": "Y", "employee_number": "hw:Wohnung 2:cd"}]
        if method == "GET" and "visitors" in path:
            return []
        if path.endswith("/schedules"):
            return [{"id": "55555555-5", "is_default": True}]
        if method == "GET" and path.endswith("/access_policies"):
            return []
        if method == "POST" and path.endswith("/users"):
            return {"id": NEW}
        if method == "POST" and path.endswith("/access_policies"):
            return {"id": POL}
        if path.endswith("/pin_codes") and method == "POST":
            return "12345678"
        if "system/logs" in path:
            return {"hits": [hit(MINE, DOOR), hit(THEIRS, DOOR), hit("", DOOR, "BLOCKED"), hit(MINE, OTHERDOOR)]}
        return None
    return People(request, "Wohnung 1", ["Gartentor"], clock=lambda: 10 ** 9), calls


run = asyncio.run


class PeopleTests(unittest.TestCase):
    def test_verlauf_nur_eigene_tueren_und_namen(self):
        p, _ = fake()
        rows = run(p.history())
        self.assertEqual([(r["who"], r["ok"]) for r in rows], [("Mama X", True), ("Jemand anderes", True), ("Unbekannt", False)])
        self.assertNotIn("Geheimer Name", str(rows))
        self.assertNotIn("Fremd", str(rows))

    def test_abgleich_zeigt_alle_aber_aendert_nur_eigene(self):
        p, calls = fake()
        p.see_all = True
        rows = run(p.history())
        self.assertNotIn("Jemand anderes", [r["who"] for r in rows])
        listed = run(p.directory())
        self.assertIn(False, [x["own"] for x in listed])
        with self.assertRaises(AccessError):
            run(p.remove_person(THEIRS))
        self.assertFalse([c for c in calls if c[0] != "GET" and "system/logs" not in c[1]])

    def test_bearbeiten_nur_eigene_und_nur_eigene_tueren(self):
        p, calls = fake()
        for args in ((THEIRS, "A", "B", ["Gartentor"]), (MINE, "", "B", ["Gartentor"]), (MINE, "A", "B", ["Wohnung 2"])):
            with self.assertRaises(AccessError):
                run(p.update_person(*args))
        self.assertFalse([c for c in calls if c[0] != "GET"])
        run(p.update_person(MINE, "Neu", "", ["Gartentor"]))
        self.assertTrue(any(c[0] == "PUT" and c[2] == {"first_name": "Neu", "last_name": "-"} for c in calls))
        self.assertIn("doors", next(x for x in run(p.with_doors()) if x["own"]))

    def test_person_nur_mit_eigenen_tueren(self):
        p, calls = fake()
        self.assertEqual(run(p.create_person("Oma", "Z", ["Gartentor"]))["id"], NEW)
        rule = next(b for m, path, b in calls if m == "POST" and path.endswith("/access_policies"))
        self.assertEqual(rule["resource"], [{"type": "door", "id": DOOR}])
        p, calls = fake()
        with self.assertRaises(AccessError):
            run(p.create_person("Oma", "Z", ["Wohnung 2"]))
        self.assertFalse([c for c in calls if c[0] != "GET"])

    def test_handy_einladung_nur_eigene_person_und_gueltige_adresse(self):
        p, calls = fake()
        for args in ((THEIRS, "a@b.de"), (MINE, "keine-adresse")):
            with self.assertRaises(AccessError):
                run(p.invite_phone(*args))
        self.assertFalse([c for c in calls if c[0] != "GET"])
        run(p.invite_phone(MINE, "a@b.de"))
        self.assertEqual(calls[-1][2], [{"user_id": MINE, "email": "a@b.de"}])

    def test_fremde_person_nicht_aenderbar(self):
        p, calls = fake()
        for job in (p.set_pin(THEIRS), p.remove_person(THEIRS), p.set_doors(THEIRS, ["Gartentor"])):
            with self.assertRaises(AccessError):
                run(job)
        self.assertFalse([c for c in calls if c[0] != "GET"])
        self.assertEqual(run(p.set_pin(MINE)), "12345678")


if __name__ == "__main__":
    unittest.main()
