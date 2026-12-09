"""Homeward Klingel: mehrere Klingeltaster an einer Tür, Meldung nur in der richtigen Wohnung.

Einstellung: siehe homeward_klingel.yaml im Ordner "packages".
Nutzt nur fest eingebaute Teile von Home Assistant: mobile_app (Handy-Mitteilung mit Knöpfen),
tts (Durchsage auf den HomePods), light (Blinken), ai_task (Bilderkennung, freiwillig).
Für Apple Home und Homey setzt der Baustein je Wohnung einen Klingel-Sensor
(binary_sensor.homeward_klingel_<wohnung>); die HomeKit Bridge nimmt ihn als linked_doorbell_sensor,
Homey bekommt ihn über die Homeward-App als Klingel.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

from .controller import Action, Apartment, Bell, DoorbellController, Door

DOMAIN = "homeward_doorbell"
_LOGGER = logging.getLogger(__name__)


def parse_config(conf: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(conf, dict):
        raise ValueError("Einstellung fehlt")
    doors = [Door(key=str(d["key"]), name=str(d["name"]), camera=d.get("camera"), unlock=d.get("unlock")) for d in conf.get("doors", [])]
    apts = []
    for a in conf.get("apartments", []):
        apts.append(Apartment(
            key=str(a["key"]), name=str(a["name"]), bell=a.get("bell"), door=a.get("door"),
            bells=[Bell(entity=str(b["bell"]), door=str(b["door"]), route=[str(x) for x in b.get("route", [])])
                   for b in a.get("bells", [])],
            notify=list(a.get("notify", [])), speakers=list(a.get("speakers", [])),
            lights=list(a.get("lights", [])), viewer=a.get("viewer"), tv=a.get("tv"),
        ))
    if not apts:
        raise ValueError("mindestens eine Wohnung nötig")
    ctl = DoorbellController(doors, apts, int(conf.get("cooldown", 10)))
    vision = conf.get("vision") or {}
    return {"ctl": ctl, "tts": conf.get("tts"), "vision": vision}


def vision_request(v: Dict[str, Any], camera: str):
    """Frage und Bilder für die Bilderkennung. Bekannte Personen: je ein Vergleichsfoto (media-source).

    Beispiel: known: [{name: "Frau Muster", image: "media-source://media_source/local/homeward/muster.jpg"}]
    """
    att = [{"media_content_id": f"media-source://camera/{camera}", "media_content_type": "image/jpeg"}]
    known = [k for k in v.get("known", []) if k.get("name") and k.get("image")]
    if v.get("prompt"):
        text = v["prompt"]
    elif known:
        lines = [f"Bild {i + 2} zeigt {k['name']}." for i, k in enumerate(known)]
        text = ("Bild 1 zeigt, wer gerade vor der Tür steht. " + " ".join(lines) +
                " Ist auf Bild 1 eine dieser Personen? Dann antworte nur mit ihrem Namen. "
                "Sonst beschreibe die Person auf Bild 1 mit höchstens fünf Wörtern, zum Beispiel "
                "'Eine ältere Frau' oder 'Ein Paketbote'.")
        att += [{"media_content_id": k["image"], "media_content_type": "image/jpeg"} for k in known]
    else:
        text = ("Wer steht vor der Tür? Antworte mit höchstens fünf Wörtern, "
                "zum Beispiel 'Eine ältere Frau' oder 'Ein Paketbote'.")
    return text, att


def clean_answer(text, names: List[str]) -> Optional[str]:
    """Antwort kürzen; nennt sie einen bekannten Namen, genau diesen zurückgeben."""
    if not text:
        return None
    t = str(text).strip().strip('"').rstrip(".").strip()
    low = t.lower()
    for n in names:
        if n.lower() in low:
            return n
    if not t or low in ("niemand", "keine person", "nobody") or len(t) > 60:
        return None
    return t


def sensor_id(apt_key: str) -> str:
    return f"binary_sensor.homeward_klingel_{apt_key}"


async def describe(hass, rt: Dict[str, Any], camera: str) -> Optional[str]:
    """Fragt die eingebaute KI-Aufgabe (ai_task), wer zu sehen ist. Ohne Einstellung: None."""
    v = rt["vision"]
    if not v.get("entity"):
        return None
    try:
        instructions, attachments = vision_request(v, camera)
        res = await asyncio.wait_for(hass.services.async_call(
            "ai_task", "generate_data",
            {"task_name": "Homeward Klingel", "entity_id": v["entity"],
             "instructions": instructions, "attachments": attachments},
            blocking=True, return_response=True), timeout=float(v.get("timeout", 8)))
        return clean_answer((res or {}).get("data"), [k["name"] for k in v.get("known", [])])
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Homeward Klingel: Bilderkennung nicht möglich: %s", err)
        return None


async def run_actions(hass, rt: Dict[str, Any], acts: List[Action]) -> None:
    call = hass.services.async_call
    for a in acts:
        try:
            if a.kind == "doorbell":
                sid = sensor_id(a.target)
                hass.states.async_set(sid, "on", {"device_class": "occupancy", "friendly_name": f"Klingel {a.target}"})
                await asyncio.sleep(0)
                hass.states.async_set(sid, "off", {"device_class": "occupancy", "friendly_name": f"Klingel {a.target}"})
            elif a.kind == "notify":
                dom, svc = a.target.split(".", 1)
                await call(dom, svc, a.data, blocking=False)
            elif a.kind == "announce" and rt.get("tts"):
                await call("tts", "speak", {"entity_id": rt["tts"], "media_player_entity_id": a.target, "message": a.data["message"]}, blocking=False)
            elif a.kind == "flash":
                await call("light", "turn_on", {"entity_id": a.target, "flash": "short"}, blocking=False)
            elif a.kind == "viewer":
                await call("homeassistant", "turn_on", {"entity_id": a.target}, blocking=False)
            elif a.kind == "tv":
                hass.async_create_task(tv_show(hass, a.target, a.data))
            elif a.kind == "unlock":
                dom = a.target.split(".", 1)[0]
                if a.target.startswith("homeward_bticino.unlock"):
                    door = a.target.split(":", 1)[1] if ":" in a.target else None
                    await call("homeward_bticino", "unlock", {"door": door} if door else {}, blocking=True)
                elif dom == "lock":
                    await call("lock", "unlock", {"entity_id": a.target}, blocking=True)
                else:
                    await call("button", "press", {"entity_id": a.target}, blocking=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Homeward Klingel: %s für %s fehlgeschlagen: %s", a.kind, a.target, err)


async def tv_show(hass, entity: str, data: Dict[str, Any], sleep=asyncio.sleep) -> str:
    """Fernseher auf die Apple TV schalten, damit das Türbild erscheint.

    War er aus: einschalten, Eingang Apple TV wählen, nach off_after Sekunden wieder aus.
    War er an: nur auf die Apple TV umschalten, wenn er schon darauf läuft, sonst nichts tun
    (das laufende Programm wird nicht unterbrochen).
    """
    st = hass.states.get(entity)
    was_off = st is None or str(st.state).lower() in ("off", "standby", "unavailable", "unknown")
    source = data.get("source", "Apple TV")
    call = hass.services.async_call
    if not was_off:
        return "laeuft"
    await call("media_player", "turn_on", {"entity_id": entity}, blocking=True)
    await call("media_player", "select_source", {"entity_id": entity, "source": source}, blocking=True)
    await sleep(int(data.get("off_after", 90)))
    st2 = hass.states.get(entity)
    if st2 is not None and st2.attributes.get("source") not in (None, source):
        return "umgeschaltet"   # jemand schaut inzwischen etwas anderes: anlassen
    await call("media_player", "turn_off", {"entity_id": entity}, blocking=True)
    return "aus"


async def on_bell(hass, rt: Dict[str, Any], bell_entity: str, now) -> List[Action]:
    ctl: DoorbellController = rt["ctl"]
    who = None
    req = ctl.describe_request(bell_entity)
    if req is not None and rt["vision"].get("entity"):
        who = await describe(hass, rt, req.target)
    acts = ctl.bell_pressed(bell_entity, now, who)
    await run_actions(hass, rt, acts)
    return acts


async def on_phone_action(hass, rt: Dict[str, Any], action: str) -> List[Action]:
    acts = rt["ctl"].phone_action(action)
    await run_actions(hass, rt, acts)
    return acts


async def async_setup(hass, config) -> bool:
    conf = config.get(DOMAIN)
    if conf is None:
        return True
    try:
        rt = parse_config(conf)
    except (KeyError, ValueError, TypeError) as err:
        _LOGGER.error("Homeward Klingel: Einstellung fehlerhaft: %s", err)
        return False
    from homeassistant.helpers.event import async_track_state_change_event
    from homeassistant.util import dt as dt_util

    ctl: DoorbellController = rt["ctl"]
    for a in ctl.apartments:
        hass.states.async_set(sensor_id(a.key), "off", {"device_class": "occupancy", "friendly_name": f"Klingel {a.name}"})

    async def _changed(event):
        new, old = event.data.get("new_state"), event.data.get("old_state")
        if new is not None and new.state == "on" and (old is None or old.state != "on"):
            await on_bell(hass, rt, new.entity_id, dt_util.now())

    async_track_state_change_event(hass, list(ctl.by_bell.keys()), _changed)

    async def _action(event):
        act = str(event.data.get("action", ""))
        if act.startswith("HOMEWARD_"):
            await on_phone_action(hass, rt, act)

    hass.bus.async_listen("mobile_app_notification_action", _action)
    return True
