"""Tests für die Lade-Modi (laufen ohne Home Assistant)."""
import asyncio, os, sys, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
from custom_components.homeward.energy import parse_config, run_tick
from custom_components.homeward.energy.chargemodes import ModeConfig, PolicyInputs, decide
from custom_components.homeward.energy.fastcharge import FastCharger, FastConfig
from fake_hass import FakeHass

TZ = timezone.utc
T0 = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)


def run(mode, solar_surplus=-8000, soc=80, house=0, grid_limit=50000, price=None, max_price=None, deadline=None, remaining=None,
        secs=600, batt_w=0, cfg=None, eco_w=4000):
    """Simulation. solar_surplus = Netzbezug ohne Lader (minus = Überschuss)."""
    c = FastCharger(cfg or FastConfig(battery_max_discharge_w=25000))
    mc = ModeConfig(grid_limit_w=grid_limit, max_price=max_price, eco_w=eco_w)
    sp = 0.0; last = None
    for t in range(0, secs, 10):
        now = T0 + timedelta(seconds=t)
        pol = decide(mode, now, PolicyInputs(price=price, deadline=deadline, remaining_kwh=remaining), mc)
        r = c.step(t, solar_surplus + house + sp, soc, batt_w, sp, True, True, pol)
        if r.setpoint_w is not None: sp = r.setpoint_w
        last = r
    return sp, last


class Modes(unittest.TestCase):
    def test_aus(self):
        self.assertEqual(run("aus")[0], 0)

    def test_solar_only(self):
        self.assertEqual(run("solar", solar_surplus=-8000)[0], 8000)       # kein Netz, keine Batterie
        self.assertEqual(run("solar", solar_surplus=-2000)[0], 0)          # unter Minimum

    def test_battery_only(self):
        sp, _ = run("batterie", solar_surplus=2000)                        # kein Solar, Haus zieht 2 kW
        self.assertEqual(sp, 23000)                                        # 25 kW Batterie minus Hausverbrauch
        self.assertEqual(run("batterie", solar_surplus=2000, soc=20)[0], 0)  # Batterie leer

    def test_solar_and_battery(self):
        self.assertEqual(run("solar_batterie", solar_surplus=-10000)[0], 35000)

    def test_grid_only(self):
        sp, _ = run("netz", solar_surplus=3000, grid_limit=30000)          # Haus zieht 3 kW, Netz bis 30 kW insgesamt
        self.assertEqual(sp, 27000)

    def test_max_from_everywhere(self):
        self.assertEqual(run("max", solar_surplus=-5000, grid_limit=50000)[0], 50000)

    def test_eco_slow(self):
        sp, _ = run("eco", solar_surplus=-20000, eco_w=7000)
        self.assertEqual(sp, 7000)                                         # nur langsam, trotz viel Überschuss
        self.assertEqual(run("eco", solar_surplus=-20000, eco_w=4000)[0], 5000)   # nie unter das Hardware-Minimum

    def test_tariff(self):
        cheap, _ = run("tarif", solar_surplus=1000, price=0.10, max_price=0.15, soc=20, grid_limit=30000)
        dear, _ = run("tarif", solar_surplus=1000, price=0.40, max_price=0.15, soc=20, grid_limit=30000)
        self.assertEqual(cheap, 30000 - 1000)
        self.assertEqual(dear, 0)

    def test_deadline_slow_and_secured(self):
        # 20 kWh bis in 10 Stunden: nötig 2 kW *1,05 -> Minimum 5 kW; es ist genug Reserve: wartet auf Solar
        d = T0 + timedelta(hours=10)
        sp, last = run("bis_uhrzeit", solar_surplus=3000, soc=20, deadline=d, remaining=20)
        self.assertEqual(sp, 0)
        self.assertIn("wartet", last.status + (decide("bis_uhrzeit", T0, PolicyInputs(deadline=d, remaining_kwh=20), ModeConfig()).reason))

    def test_deadline_forces_grid_when_tight(self):
        d = T0 + timedelta(hours=1.5)
        sp, _ = run("bis_uhrzeit", solar_surplus=3000, soc=20, deadline=d, remaining=60, secs=300)
        self.assertGreaterEqual(sp, 40000)                                # 60 kWh in 1,5 h: etwa 42 kW nötig

    def test_deadline_cheap_power_slow(self):
        d = T0 + timedelta(hours=8)
        pol = decide("bis_uhrzeit", T0, PolicyInputs(price=0.05, deadline=d, remaining_kwh=40), ModeConfig(max_price=0.10))
        self.assertEqual(pol.reason, "günstiger Strom")
        self.assertAlmostEqual(pol.cap_w, 40 * 1000 / 8 * 1.05)           # langsam: genau so schnell wie nötig

    def test_deadline_done_or_missed(self):
        d = T0 + timedelta(hours=3)
        self.assertTrue(decide("bis_uhrzeit", T0, PolicyInputs(deadline=d, remaining_kwh=0), ModeConfig()).stop)
        late = decide("bis_uhrzeit", T0, PolicyInputs(deadline=T0 - timedelta(hours=1), remaining_kwh=10), ModeConfig())
        self.assertEqual(late.required_w, 50000)

    def test_unknown_mode_stops(self):
        self.assertTrue(decide("quatsch", T0, PolicyInputs(), ModeConfig()).stop)


CONF = {"interval": 10, "grid_power": "sensor.netz", "battery_soc": "sensor.batterie", "battery_power": "sensor.batterie_w",
        "fast_charger": {"power": "sensor.hyc", "mode_entity": "input_select.lademodus", "price_entity": "sensor.preis", "max_price": 0.15,
                         "deadline_entity": "input_datetime.fertig", "target_energy_entity": "input_number.kwh",
                         "session_energy_entity": "sensor.geladen", "grid_import_limit_w": 30000,
                         "setpoint": {"type": "number", "entity": "number.hyc", "unit": "kW"}}}


class Wrapper(unittest.TestCase):
    def hass(self, mode):
        h = FakeHass()
        h.set("sensor.netz", "1000", {"unit_of_measurement": "W"}); h.set("sensor.batterie", "20"); h.set("sensor.batterie_w", "0", {"unit_of_measurement": "W"})
        h.set("sensor.hyc", "0", {"unit_of_measurement": "W"}); h.set("input_select.lademodus", mode); h.set("sensor.preis", "0.10")
        h.set("input_datetime.fertig", "20:00:00"); h.set("input_number.kwh", "40"); h.set("sensor.geladen", "0"); h.set("number.hyc", "0")
        return h

    def test_mode_from_helper_and_tariff(self):
        h = self.hass("tarif"); rt = parse_config(CONF)
        for t in range(0, 120, 10):
            asyncio.run(run_tick(h, rt, t, T0))
        v = [x["value"] for d, s, x, _ in h.calls if d == "number"]
        self.assertTrue(v and max(v) > 0)
        self.assertEqual(h.states.get("sensor.homeward_energy_fast_status").attributes["modus"], "tarif")

    def test_off_and_unknown_state(self):
        h = self.hass("aus"); rt = parse_config(CONF)
        for t in range(0, 120, 10):
            asyncio.run(run_tick(h, rt, t, T0))
        self.assertEqual([x for d, s, x, _ in h.calls if d == "number"], [])

    def test_bad_mode_in_config(self):
        bad = {"interval": 10, "grid_power": "sensor.netz", "fast_charger": {"mode": "quatsch", "setpoint": {"type": "number", "entity": "number.x"}}}
        with self.assertRaises(ValueError):
            parse_config(bad)

    def test_deadline_mode_reads_helpers(self):
        h = self.hass("bis_uhrzeit"); h.set("sensor.preis", "0.50")
        rt = parse_config(CONF)
        now = datetime(2026, 12, 7, 18, 30, tzinfo=TZ)                  # 1,5 h bis 20:00, 40 kWh offen: eng
        for t in range(0, 200, 10):
            asyncio.run(run_tick(h, rt, t, now))
        v = [x["value"] for d, s, x, _ in h.calls if d == "number"]
        self.assertTrue(v and max(v) >= 20.0)                            # kW, erzwungen



class WallboxModes(unittest.TestCase):
    def conf(self, mode, **extra):
        wb = {"power": "sensor.wb", "max_current_entity": "number.wbstrom", "pause_switch": "switch.wbpause", "mode": mode,
              "battery_max_discharge_w": 8000}
        wb.update(extra)
        return {"interval": 10, "grid_power": "sensor.netz", "battery_soc": "sensor.batterie", "wallbox": wb}

    def hass(self, grid="2000", soc="60"):
        h = FakeHass()
        h.set("sensor.netz", grid, {"unit_of_measurement": "W"}); h.set("sensor.batterie", soc)
        h.set("sensor.wb", "0", {"unit_of_measurement": "W"}); h.set("number.wbstrom", "6"); h.set("switch.wbpause", "off")
        return h

    def drive(self, conf, h, secs=400):
        rt = parse_config(conf)
        for t in range(0, secs, 10):
            asyncio.run(run_tick(h, rt, t, T0))
        return [x["value"] for d, s, x, _ in h.calls if d == "number"]

    def test_grid_mode_charges_without_sun(self):
        v = self.drive(self.conf("netz", grid_import_limit_w=11000), self.hass(grid="2000"))
        self.assertTrue(v)
        self.assertEqual(max(v), 13)                                    # (11000-2000)/690 = 13 A

    def test_solar_mode_waits_without_sun(self):
        self.assertEqual(self.drive(self.conf("solar"), self.hass(grid="2000")), [])

    def test_battery_mode(self):
        v = self.drive(self.conf("batterie"), self.hass(grid="1000", soc="60"))
        self.assertTrue(v and max(v) >= 6)

    def test_eco_caps_current(self):
        v = self.drive(self.conf("eco", eco_w=4140), self.hass(grid="-12000"))
        self.assertEqual(max(v), 6)

    def test_off_never_charges(self):
        self.assertEqual(self.drive(self.conf("aus"), self.hass(grid="-12000")), [])

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            parse_config(self.conf("quatsch"))


if __name__ == "__main__":
    unittest.main()

class Fest(__import__("unittest").TestCase):
    def test_fixed_and_blocked(self):
        from custom_components.homeward.energy.chargemodes import decide, PolicyInputs, ModeConfig
        from datetime import datetime
        now = datetime(2026, 12, 8, 12)
        p = decide("fest", now, PolicyInputs(fixed_w=3000), ModeConfig())
        self.assertEqual((p.cap_w, p.required_w, p.stop), (3000, 3000, False))
        self.assertTrue(decide("fest", now, PolicyInputs(), ModeConfig()).stop)
        self.assertEqual(decide("fest", now, PolicyInputs(fixed_w=90000), ModeConfig(max_w=22000)).cap_w, 22000)
        self.assertTrue(decide("gesperrt", now, PolicyInputs(), ModeConfig()).stop)
