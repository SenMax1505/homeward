"""Homeward Energie: Überschuss-Laden der Wallbox und Anheben der Wärmepumpe.

Liest Netzleistung, Batterie und Wallbox aus Home Assistant und stellt über die normalen
Aktionen number.set_value und switch.turn_on/turn_off. Sonst nichts.

Einstellung in configuration.yaml: siehe homeward_energy.yaml im Ordner "packages".
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, Optional

from .controller import Action, EnergyConfig, EnergyController, Inputs
from .fastcharge import FastCharger, FastConfig
from .chargemodes import MODES, ModeConfig, PolicyInputs, decide

DOMAIN = "homeward_energy"
SURPLUS_ENTITY = "sensor.homeward_energy_surplus"
STATUS_ENTITY = "sensor.homeward_energy_status"
FAST_STATUS_ENTITY = "sensor.homeward_energy_fast_status"
_LOGGER = logging.getLogger(__name__)
_BAD = ("unavailable", "unknown", "none", "")


class Runtime:
    def __init__(self, conf: Dict[str, Any], cfg: EnergyConfig, controller: Optional[EnergyController],
                 fast: Optional[FastCharger] = None):
        self.conf = conf
        self.cfg = cfg
        self.controller = controller
        self.fast = fast
        self.interval = int(conf.get("interval", 10))


def parse_config(conf: Dict[str, Any]) -> Runtime:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    if "grid_power" not in conf:
        raise ValueError("grid_power fehlt")
    wb = conf.get("wallbox") or {}
    cfg = EnergyConfig(
        grid_import_positive=bool(conf.get("grid_import_positive", True)),
        battery_charge_positive=bool(conf.get("battery_charge_positive", True)),
        voltage=float(wb.get("voltage", 230)),
        phases=int(wb.get("phases", 3)),
        min_amps=int(wb.get("min_current", 6)),
        max_amps=int(wb.get("max_current", 16)),
        ev_min_soc=float(conf.get("ev_min_soc", 80)),
        hp_min_soc=float(conf.get("heatpump_min_soc", 90)),
        start_delay_s=int(conf.get("start_delay", 120)),
        stop_delay_s=int(conf.get("stop_delay", 300)),
    )
    if not 1 <= cfg.phases <= 3:
        raise ValueError("phases muss 1 bis 3 sein")
    if not 6 <= cfg.min_amps <= cfg.max_amps <= 32:
        raise ValueError("Ladestrom muss 6 <= min <= max <= 32 A sein")
    if not 5 <= int(conf.get("interval", 10)) <= 300:
        raise ValueError("interval muss zwischen 5 und 300 Sekunden liegen")
    if wb and "max_current_entity" not in wb:
        raise ValueError("wallbox.max_current_entity fehlt")
    wbm = conf.get("wallbox") or {}
    if wbm.get("mode") is not None and wbm["mode"] not in MODES:
        raise ValueError("wallbox.mode unbekannt: " + str(wbm["mode"]))
    cfg.battery_max_discharge_w = float(wbm.get("battery_max_discharge_w", 0))
    cfg.battery_floor_soc = float(wbm.get("battery_floor_soc", 30))
    wbm["_modecfg"] = ModeConfig(
        grid_limit_w=float(wbm.get("grid_import_limit_w", cfg.max_amps * cfg.voltage * cfg.phases)),
        eco_w=float(wbm.get("eco_w", cfg.min_amps * cfg.voltage * cfg.phases)),
        max_price=float(wbm["max_price"]) if wbm.get("max_price") is not None else None,
        max_w=cfg.max_amps * cfg.voltage * cfg.phases, min_w=cfg.min_amps * cfg.voltage * cfg.phases,
        slack_h=float(wbm.get("slack_h", 1.0))) if wbm else None
    fast = _parse_fast(conf) if conf.get("fast_charger") else None
    controller = EnergyController(cfg) if (wb or conf.get("heatpump")) else None
    if controller is None and fast is None:
        raise ValueError("weder wallbox noch heatpump noch fast_charger angegeben")
    return Runtime(conf, cfg, controller, fast)


def _parse_fast(conf: Dict[str, Any]) -> FastCharger:
    f = conf["fast_charger"]
    sp = f.get("setpoint")
    if not isinstance(sp, dict) or sp.get("type") not in ("modbus", "number"):
        raise ValueError("fast_charger.setpoint.type muss modbus oder number sein")
    if sp["type"] == "modbus" and not all(k in sp for k in ("hub", "address")):
        raise ValueError("fast_charger.setpoint braucht hub und address")
    if sp["type"] == "number" and "entity" not in sp:
        raise ValueError("fast_charger.setpoint braucht entity")
    cfg = FastConfig(
        max_w=float(f.get("max_w", 50000)),
        min_w=float(f.get("min_w", 5000)),
        battery_floor_soc=float(f.get("battery_floor_soc", 30)),
        battery_max_discharge_w=float(f.get("battery_max_discharge_w", 20000)),
        grid_import_limit_w=float(f.get("grid_import_limit_w", 0)),
        main_limit_w=float(f["main_limit_w"]) if f.get("main_limit_w") is not None else None,
        ramp_up_w=float(f.get("ramp_up_w", 5000)),
        start_delay_s=int(f.get("start_delay", 30)),
        stop_delay_s=int(f.get("stop_delay", 120)),
        grid_import_positive=bool(conf.get("grid_import_positive", True)),
        battery_charge_positive=bool(conf.get("battery_charge_positive", True)),
    )
    if not 0 < cfg.min_w <= cfg.max_w:
        raise ValueError("fast_charger: min_w muss kleiner als max_w sein")
    mode = f.get("mode")
    if mode is not None and mode not in MODES:
        raise ValueError("fast_charger.mode unbekannt: " + str(mode))
    f["_modecfg"] = ModeConfig(
        grid_limit_w=float(f.get("grid_import_limit_w", 50000)) or 50000.0,
        eco_w=float(f.get("eco_w", 4000)),
        max_price=float(f["max_price"]) if f.get("max_price") is not None else None,
        max_w=cfg.max_w, min_w=cfg.min_w, slack_h=float(f.get("slack_h", 1.0)))
    return FastCharger(cfg)


def _watts(state) -> Optional[float]:
    if state is None or str(state.state).lower() in _BAD:
        return None
    try:
        v = float(state.state)
    except (TypeError, ValueError):
        return None
    unit = state.attributes.get("unit_of_measurement")
    if unit == "kW":
        return v * 1000.0
    if unit == "MW":
        return v * 1_000_000.0
    return v


def _number(state) -> Optional[float]:
    if state is None or str(state.state).lower() in _BAD:
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _on(state) -> Optional[bool]:
    if state is None or str(state.state).lower() in _BAD:
        return None
    return str(state.state).lower() in ("on", "true", "connected", "plugged", "charging")


def read_inputs(hass, conf: Dict[str, Any]) -> Inputs:
    st = hass.states.get
    wb = conf.get("wallbox") or {}
    hp = conf.get("heatpump") or {}
    return Inputs(
        grid_w=_watts(st(conf["grid_power"])),
        battery_soc=_number(st(conf["battery_soc"])) if conf.get("battery_soc") else None,
        battery_w=_watts(st(conf["battery_power"])) if conf.get("battery_power") else None,
        ev_power_w=_watts(st(wb["power"])) if wb.get("power") else None,
        car_connected=_on(st(wb["car_connected"])) if wb.get("car_connected") else None,
        ev_charging_allowed=_on(st(wb["pause_switch"])) if wb.get("pause_switch") else None,
        hp_boost_on=_on(st(hp["boost_switch"])) if hp.get("boost_switch") else None,
    )


async def _apply(hass, rt: Runtime, action: Action) -> None:
    wb = rt.conf.get("wallbox") or {}
    hp = rt.conf.get("heatpump") or {}
    call = hass.services.async_call
    if action.kind == "ev_current":
        await call("number", "set_value", {"entity_id": wb["max_current_entity"], "value": int(action.value)}, blocking=True)
    elif action.kind == "ev_pause":
        if wb.get("pause_switch"):
            await call("switch", "turn_off", {"entity_id": wb["pause_switch"]}, blocking=True)
        else:
            await call("number", "set_value", {"entity_id": wb["max_current_entity"], "value": rt.cfg.min_amps}, blocking=True)
    elif action.kind == "ev_resume":
        if wb.get("pause_switch"):
            await call("switch", "turn_on", {"entity_id": wb["pause_switch"]}, blocking=True)
    elif action.kind in ("hp_on", "hp_off") and hp.get("modbus"):
        m = hp["modbus"]
        slave = int(m.get("slave", 1))
        hub = m["hub"]
        # Heliotherm RCG X, Anforderungsprofil 3: Register 117 = Anforderung, 125 = Aufnahmeleistung in W
        await call("modbus", "write_register", {"hub": hub, "slave": slave, "address": 117, "value": 1 if action.kind == "hp_on" else 0}, blocking=True)
        if action.kind == "hp_on":
            await call("modbus", "write_register", {"hub": hub, "slave": slave, "address": 125, "value": int(m.get("power_w", 2000))}, blocking=True)
    elif action.kind in ("hp_on", "hp_off") and hp.get("boost_switch"):
        await call("switch", "turn_on" if action.kind == "hp_on" else "turn_off", {"entity_id": hp["boost_switch"]}, blocking=True)


async def _apply_fast(hass, rt: Runtime, watts: float) -> None:
    sp = rt.conf["fast_charger"]["setpoint"]
    if sp["type"] == "modbus":
        scale = float(sp.get("scale", 1))
        data = {"hub": sp["hub"], "address": int(sp["address"]), "slave": int(sp.get("slave", 1)),
                "value": int(round(watts / scale))}
        if int(sp.get("words", 1)) == 2:          # 32 Bit (zum Beispiel Alpitronic): höheres Wort zuerst
            w = int(round(watts / scale))
            data["value"] = [(w >> 16) & 0xFFFF, w & 0xFFFF]
        await hass.services.async_call("modbus", "write_register", data, blocking=True)
    else:
        value = watts / 1000.0 if sp.get("unit", "W") == "kW" else watts
        await hass.services.async_call("number", "set_value", {"entity_id": sp["entity"], "value": value}, blocking=True)


def _deadline(state, now):
    """Zielzeit aus input_datetime (nur Uhrzeit, Datum oder beides): nächste Ausprägung ab jetzt."""
    from datetime import datetime as _dt, timedelta
    if state is None or str(state.state).lower() in _BAD:
        return None
    txt = str(state.state).strip()
    try:
        if " " in txt or "T" in txt:
            d = _dt.fromisoformat(txt.replace("Z", ""))
            return d.replace(tzinfo=now.tzinfo) if d.tzinfo is None else d
        hh, mm = txt.split(":")[:2]
        d = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        return d if d > now else d + timedelta(days=1)
    except (ValueError, TypeError):
        return None


def _policy(hass, f, now, grid_ok):
    st = hass.states.get
    mode = f.get("mode")
    if f.get("mode_entity"):
        s = st(f["mode_entity"])
        if s is not None and str(s.state) in MODES:
            mode = str(s.state)
    if mode is None:
        return None, None
    price = _number(st(f["price_entity"])) if f.get("price_entity") else None
    remaining = None
    if f.get("target_energy_entity"):
        target = _number(st(f["target_energy_entity"]))
        done = _number(st(f["session_energy_entity"])) if f.get("session_energy_entity") else 0.0
        if target is not None:
            remaining = max(0.0, target - (done or 0.0))
    elif f.get("target_soc_entity") and f.get("car_soc_entity") and f.get("battery_kwh"):
        t, c = _number(st(f["target_soc_entity"])), _number(st(f["car_soc_entity"]))
        if t is not None and c is not None:
            remaining = max(0.0, (t - c) / 100.0 * float(f["battery_kwh"]))
    deadline = _deadline(st(f["deadline_entity"]), now) if f.get("deadline_entity") else None
    fixed = _number(st(f["power_entity"])) if f.get("power_entity") else None   # in kW
    fixed_w = fixed * 1000.0 if fixed is not None else None
    pol = decide(mode, now, PolicyInputs(price=price, deadline=deadline, remaining_kwh=remaining, fixed_w=fixed_w), f["_modecfg"])
    if not grid_ok and not pol.required_w:
        pol.grid_w = 0.0
    return pol, mode


async def run_tick(hass, rt: Runtime, now_s: float, now_dt=None) -> Dict[str, Any]:
    """Ein Durchlauf. now_s = laufende Zeit in Sekunden (nur für Wartezeiten)."""
    inputs = read_inputs(hass, rt.conf)
    out: Dict[str, Any] = {}
    wallbox_given = bool(rt.conf.get("wallbox"))
    if now_dt is None:
        from datetime import datetime as _dt
        now_dt = _dt.now().astimezone()
    wb_pol = None
    if wallbox_given and (rt.conf["wallbox"].get("mode") or rt.conf["wallbox"].get("mode_entity")):
        gok = True
        if rt.conf["wallbox"].get("grid_charge_entity"):
            gok = bool(_on(hass.states.get(rt.conf["wallbox"]["grid_charge_entity"])))
        wb_pol, _m = _policy(hass, rt.conf["wallbox"], now_dt, gok)
    if rt.controller is not None:
        result = rt.controller.step(now_s, inputs, wb_pol)
        for action in result.actions:
            if action.kind.startswith("ev_") and not wallbox_given:
                continue
            try:
                await _apply(hass, rt, action)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Homeward Energie: %s fehlgeschlagen: %s", action.kind, err)
        if result.surplus_w is not None:
            hass.states.async_set(SURPLUS_ENTITY, result.surplus_w, {
                "friendly_name": "Homeward Überschuss", "unit_of_measurement": "W", "device_class": "power"})
        hass.states.async_set(STATUS_ENTITY, result.status or "ok", {
            "friendly_name": "Homeward Energie", "ladestrom_a": result.ev_target_a})
        out.update({"status": result.status, "surplus_w": result.surplus_w, "ev_target_a": result.ev_target_a,
                    "actions": [(a.kind, a.value) for a in result.actions]})

    if rt.fast is not None:
        f = rt.conf["fast_charger"]
        st = hass.states.get
        charger_w = _watts(st(f["power"])) if f.get("power") else None
        car = _on(st(f["car_connected"])) if f.get("car_connected") else None
        grid_ok = True
        if f.get("grid_charge_entity"):            # Schalter "Laden aus dem Netz erlaubt"
            grid_ok = bool(_on(st(f["grid_charge_entity"])))
        if now_dt is None:
            from datetime import datetime as _dt
            now_dt = _dt.now().astimezone()
        pol, mode = _policy(hass, f, now_dt, grid_ok)
        fres = rt.fast.step(now_s, inputs.grid_w, inputs.battery_soc, inputs.battery_w, charger_w, car, grid_ok, pol)
        if fres.setpoint_w is not None:
            try:
                await _apply_fast(hass, rt, fres.setpoint_w)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Homeward Energie: Schnelllader-Sollwert fehlgeschlagen: %s", err)
        hass.states.async_set(FAST_STATUS_ENTITY, fres.status, {
            "friendly_name": "Homeward Schnelllader", "sollwert_w": fres.setpoint_w,
            "verfuegbar_w": None if fres.available_w is None else round(fres.available_w),
            "modus": mode, "grund": pol.reason if pol else None})
        out["fast"] = {"status": fres.status, "setpoint_w": fres.setpoint_w, "available_w": fres.available_w}
    return out


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (KeyError, ValueError, TypeError) as err:
        _LOGGER.error("Homeward Energie: Einstellung fehlerhaft: %s", err)
        return False

    import time
    from homeassistant.helpers.event import async_track_time_interval

    async def _tick(_now=None):
        try:
            await run_tick(hass, rt, time.monotonic())
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Homeward Energie: Durchlauf fehlgeschlagen")

    async_track_time_interval(hass, _tick, timedelta(seconds=rt.interval))
    hass.async_create_task(_tick())
    _LOGGER.info("Homeward Energie gestartet")
    return True
