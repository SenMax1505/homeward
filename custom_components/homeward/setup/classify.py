"""Homeward Einrichtung: Geräte sortieren und Apple-Bridges planen (reine Logik, ohne Home Assistant).

Ein Eintrag ist ein Wörterbuch mit: entity_id, platform, device_class, name, disabled (optional).
"""

from __future__ import annotations

from typing import Any, Dict, List

# Reihenfolge = Reihenfolge der Bridges in Apple Home
CATEGORIES = [
    ("licht", "Licht"),
    ("rolllaeden", "Rollläden und Jalousien"),
    ("heizung", "Heizung"),
    ("tueren", "Türen und Tore"),
    ("sicherheit", "Sicherheit"),
    ("kameras", "Kameras"),
    ("sensoren", "Sensoren"),
    ("steckdosen", "Steckdosen und Schalter"),
    ("medien", "Fernseher und Musik"),
]
LABEL = dict(CATEGORIES)

SENSOR_CLASSES = {"temperature", "humidity", "illuminance", "carbon_dioxide", "pm25", "pm10", "aqi", "battery"}
SECURITY_BINARY = {"smoke", "carbon_monoxide", "gas", "door", "window", "opening", "garage_door",
                   "motion", "occupancy", "presence", "moisture", "tamper", "safety", "vibration"}
COVER_DOORS = {"garage", "gate", "door"}


def _domain(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def category_of(e: Dict[str, Any]) -> str:
    """Name der Gruppe oder "" wenn das Gerät nicht an Apple Home soll."""
    eid = str(e.get("entity_id") or "")
    if not eid or e.get("disabled"):
        return ""
    if str(e.get("platform") or "").startswith("homeward"):
        return ""
    d, dc = _domain(eid), str(e.get("device_class") or "")
    if d == "light":
        return "licht"
    if d == "cover":
        return "tueren" if dc in COVER_DOORS else "rolllaeden"
    if d in ("climate", "valve", "water_heater", "humidifier", "fan"):
        return "heizung" if d in ("climate", "valve", "water_heater") else "steckdosen"
    if d == "lock":
        return "tueren"
    if d in ("alarm_control_panel", "siren"):
        return "sicherheit"
    if d == "binary_sensor":
        return "sicherheit" if dc in SECURITY_BINARY else ""
    if d == "camera":
        return "kameras"
    if d == "sensor":
        return "sensoren" if dc in SENSOR_CLASSES else ""
    if d in ("switch", "input_boolean", "scene", "script"):
        return "steckdosen"
    if d in ("media_player", "remote"):
        return "medien"
    return ""


def sort_entities(entities: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {k: [] for k, _ in CATEGORIES}
    for e in entities:
        c = category_of(e)
        if c:
            out[c].append(e["entity_id"])
    for v in out.values():
        v.sort()
    return {k: v for k, v in out.items() if v}


def plan_bridges(sorted_ents: Dict[str, List[str]], limit: int = 140, base_port: int = 21200) -> List[Dict[str, Any]]:
    """Je Gruppe eine Bridge; mehr als `limit` Geräte werden auf weitere Bridges verteilt (Apple erlaubt höchstens 150)."""
    if limit < 1 or limit > 149:
        raise ValueError("limit muss zwischen 1 und 149 liegen")
    bridges: List[Dict[str, Any]] = []
    port = base_port
    for key, label in CATEGORIES:
        ids = sorted_ents.get(key) or []
        if not ids:
            continue
        parts = [ids[i:i + limit] for i in range(0, len(ids), limit)]
        for n, chunk in enumerate(parts, 1):
            name = "Homeward " + label + ("" if len(parts) == 1 else " " + str(n))
            bridges.append({"name": name, "port": port, "category": key, "entities": chunk})
            port += 1
    return bridges


def render_homekit_yaml(bridges: List[Dict[str, Any]]) -> str:
    """Datei für Home Assistant: je Bridge ein Eintrag; Apple-Code erscheint in Home Assistant als Benachrichtigung."""
    lines = ["# Von Homeward Einrichtung erzeugt. Nicht von Hand ändern, bei Bedarf neu erzeugen.", "homekit:"]
    for b in bridges:
        lines += ["  - name: " + _q(b["name"]), "    port: %d" % b["port"], "    filter:", "      include_entities:"]
        lines += ["        - " + eid for eid in b["entities"]]
    return "\n".join(lines) + "\n"


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def summary(sorted_ents: Dict[str, List[str]], bridges: List[Dict[str, Any]]) -> str:
    total = sum(len(v) for v in sorted_ents.values())
    lines = ["%d Geräte sortiert, %d Apple-Bridges geplant:" % (total, len(bridges))]
    for b in bridges:
        lines.append("- %s: %d Geräte (Port %d)" % (b["name"], len(b["entities"]), b["port"]))
    return "\n".join(lines)
