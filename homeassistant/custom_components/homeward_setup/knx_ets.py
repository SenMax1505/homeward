"""Homeward Einrichtung: KNX-Geräte aus dem ETS-Export (Gruppenadressen als CSV) anlegen.

Der Elektriker exportiert in der ETS die Gruppenadressen (CSV). Namen wie
"Wohnzimmer Decke Schalten", "Wohnzimmer Decke Status", "Küche Rollladen Position" werden zu Geräten
zusammengesetzt. Was nicht erkannt wird, steht in der Liste "unklar" und wird von Hand ergänzt.
Reine Logik, ohne Home Assistant. Nicht an einer echten Anlage getestet.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List, Tuple

# Endungen im Namen -> Funktion. Längere zuerst.
SUFFIXES: List[Tuple[str, str]] = [
    ("position status", "pos_state"), ("position rückmeldung", "pos_state"), ("position rueckmeldung", "pos_state"),
    ("helligkeit status", "bri_state"), ("helligkeit rückmeldung", "bri_state"), ("helligkeit rueckmeldung", "bri_state"),
    ("lamellen status", "ang_state"), ("neigung status", "ang_state"),
    ("lamellen position", "angle"), ("neigung position", "angle"), ("lamellen", "angle"), ("neigung", "angle"),
    ("auf/ab", "move"), ("auf ab", "move"), ("fahren", "move"), ("lang", "move"),
    ("stopp", "stop"), ("stop", "stop"), ("schritt", "stop"),
    ("position", "position"), ("pos", "position"),
    ("dimmen", "dim"), ("heller dunkler", "dim"), ("heller/dunkler", "dim"),
    ("helligkeit", "bri"), ("dimmwert", "bri"), ("wert", "bri"),
    ("schalten status", "state"), ("schalten rückmeldung", "state"), ("rückmeldung", "state"), ("rueckmeldung", "state"),
    ("status", "state"),
    ("schalten", "switch"), ("ein/aus", "switch"), ("ein aus", "switch"),
    ("temperatur", "temp"), ("ist-temperatur", "temp"),
]
LIGHT_WORDS = ("licht", "lampe", "leuchte", "spot", "decke", "wand", "strahler", "led", "pendel", "stehlampe")


def _dpt_main(dpt: str) -> int:
    m = re.search(r"(?:DPST|DPT)-(\d+)", dpt or "")
    return int(m.group(1)) if m else 0


def parse_ets_csv(text: str) -> List[Dict[str, str]]:
    """Liest den ETS-Export. Unterstützt Spalten 'Group name;Address;...;DatapointType' (ETS 5/6)."""
    text = text.lstrip("\ufeff")
    first = text.splitlines()[0] if text.strip() else ""
    delim = ";" if first.count(";") >= first.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        return []
    head = [h.strip().lower() for h in rows[0]]
    def col(*names):
        for n in names:
            if n in head:
                return head.index(n)
        return -1
    ni, ai, di = col("group name", "gruppenname", "name"), col("address", "adresse"), col("datapointtype", "datapoint type", "datenpunkttyp")
    if ni < 0 or ai < 0:
        raise ValueError("Spalten 'Group name' und 'Address' nicht gefunden: bitte die Gruppenadressen aus der ETS als CSV exportieren")
    out = []
    for r in rows[1:]:
        if len(r) <= max(ni, ai):
            continue
        addr = r[ai].strip()
        if not re.fullmatch(r"\d+/\d+/\d+", addr) and not re.fullmatch(r"\d+/\d+", addr):
            continue  # Hauptgruppen-Zeilen wie "1/-/-"
        out.append({"name": r[ni].strip(), "address": addr, "dpt": (r[di].strip() if di >= 0 and len(r) > di else "")})
    return out


def split_name(name: str) -> Tuple[str, str]:
    """('Wohnzimmer Decke', 'switch') aus 'Wohnzimmer Decke Schalten'; Funktion leer wenn nicht erkannt."""
    low = " ".join(name.replace("_", " ").replace("-", "-").split())
    lo = low.lower()
    for suf, fn in SUFFIXES:
        if lo.endswith(" " + suf) or lo == suf:
            base = low[: len(low) - len(suf)].strip(" -/")
            return (base, fn) if base else ("", "")
    return low, ""


def build_devices(gas: List[Dict[str, str]]) -> Dict[str, Any]:
    groups: Dict[str, Dict[str, str]] = {}
    unclear: List[Dict[str, str]] = []
    for g in gas:
        base, fn = split_name(g["name"])
        if not fn:
            unclear.append(g)
            continue
        # Typprüfung: Temperatur muss 9.x sein, Schalten/Status 1.x oder unbekannt
        main = _dpt_main(g["dpt"])
        if fn == "temp" and main not in (0, 9):
            unclear.append(g)
            continue
        groups.setdefault(base, {}).setdefault(fn, g["address"])
    devices = {"light": [], "cover": [], "switch": [], "sensor": []}
    for base, f in sorted(groups.items()):
        if "position" in f or "move" in f:
            d = {"name": base, "move_long_address": f.get("move"), "stop_address": f.get("stop"),
                 "position_address": f.get("position"), "position_state_address": f.get("pos_state"),
                 "angle_address": f.get("angle"), "angle_state_address": f.get("ang_state")}
            devices["cover"].append({k: v for k, v in d.items() if v})
        elif "dim" in f or "bri" in f:
            d = {"name": base, "address": f.get("switch"), "state_address": f.get("state"),
                 "brightness_address": f.get("bri"), "brightness_state_address": f.get("bri_state")}
            if "dim" in f:
                d["brightness_address"] = d.get("brightness_address") or f["dim"]
            devices["light"].append({k: v for k, v in d.items() if v})
        elif "switch" in f:
            d = {"name": base, "address": f["switch"], "state_address": f.get("state")}
            kind = "light" if any(w in base.lower() for w in LIGHT_WORDS) else "switch"
            devices[kind].append({k: v for k, v in d.items() if v})
        elif "temp" in f:
            devices["sensor"].append({"name": base + " Temperatur", "state_address": f["temp"], "type": "temperature"})
        else:
            for fn, addr in f.items():
                unclear.append({"name": base + " " + fn, "address": addr, "dpt": ""})
    return {"devices": devices, "unclear": unclear}


def render_knx_yaml(devices: Dict[str, List[Dict[str, str]]]) -> str:
    lines = ["# Von Homeward Einrichtung aus dem ETS-Export erzeugt.", "knx:"]
    for kind in ("light", "cover", "switch", "sensor"):
        items = devices.get(kind) or []
        if not items:
            continue
        lines.append("  %s:" % kind)
        for d in items:
            first = True
            for k, v in d.items():
                lines.append(("    - " if first else "      ") + k + ": " + _y(v))
                first = False
    return "\n".join(lines) + "\n"


def _y(v: str) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def report(result: Dict[str, Any]) -> str:
    d = result["devices"]
    lines = ["KNX: %d Lichter, %d Rollläden/Jalousien, %d Schalter, %d Sensoren erkannt." %
             (len(d["light"]), len(d["cover"]), len(d["switch"]), len(d["sensor"]))]
    if result["unclear"]:
        lines.append("%d Gruppenadressen nicht erkannt, von Hand ergänzen:" % len(result["unclear"]))
        lines += ["- %s (%s)" % (u["name"], u["address"]) for u in result["unclear"][:50]]
    return "\n".join(lines)
