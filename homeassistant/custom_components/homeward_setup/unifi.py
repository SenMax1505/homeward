"""Homeward Einrichtung: UniFi in Home Assistant erkennen und Türen für die Klingel vorschlagen.

UniFi (Netzwerk, Protect-Kameras, Access-Türen) wird von Home Assistant über seine eigenen Bausteine eingebunden.
Dafür braucht es Zugangsdaten bzw. einen Schlüssel der UniFi-Konsole; die gibt nur ein Mensch ein.
Homeward erkennt, was schon da ist, sortiert es und schlägt die Türen für die Klingel vor.
Reine Logik, ohne Home Assistant. Nicht an einer echten Anlage getestet; welche Bausteine genau
heißen, ist bei neuen Home-Assistant-Versionen zu prüfen.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

PLATFORMS = {"unifi": "Netzwerk", "unifiprotect": "Kameras (Protect)", "unifi_access": "Türen (Access)"}
HELP = {
    "unifi": "Einstellungen > Geräte & Dienste > Integration hinzufügen > UniFi Network",
    "unifiprotect": "Einstellungen > Geräte & Dienste > Integration hinzufügen > UniFi Protect",
    "unifi_access": "Einstellungen > Geräte & Dienste > Integration hinzufügen > UniFi Access (falls nicht vorhanden: Version von Home Assistant prüfen)",
}


def detect(entities: List[Dict[str, Any]]) -> Dict[str, Any]:
    found = {p: 0 for p in PLATFORMS}
    for e in entities:
        p = str(e.get("platform") or "")
        if p in found and not e.get("disabled"):
            found[p] += 1
    missing = [p for p, n in found.items() if n == 0]
    return {"found": found, "missing": missing, "help": {p: HELP[p] for p in missing}}


def _tokens(name: str) -> set:
    t = re.findall(r"[a-zäöüß0-9]+", (name or "").lower())
    stop = {"kamera", "camera", "tür", "tuer", "door", "lock", "schloss", "öffnen", "oeffnen", "unlock", "reader", "leser", "hub", "g3", "pro", "uvc", "ai", "theta"}
    return {x for x in t if x not in stop and len(x) > 2}


def _key(name: str) -> str:
    k = re.sub(r"[^a-z0-9]+", "_", (name or "tuer").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")).strip("_")
    return k or "tuer"


def suggest_doors(entities: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Türen für homeward_klingel: Schloss aus UniFi Access, Kamera aus UniFi Protect mit ähnlichem Namen."""
    locks = [e for e in entities if not e.get("disabled") and str(e["entity_id"]).startswith(("lock.", "button."))
             and str(e.get("platform") or "") in ("unifi_access", "unifiprotect")
             and re.search(r"lock|unlock|door|tür|tuer|öffn|oeffn|schloss|gate|tor", (e.get("name") or e["entity_id"]).lower())]
    cams = [e for e in entities if not e.get("disabled") and str(e["entity_id"]).startswith("camera.")
            and str(e.get("platform") or "") == "unifiprotect"]
    doors, used, seen = [], set(), set()
    for lk in sorted(locks, key=lambda e: e["entity_id"]):
        name = (lk.get("name") or lk["entity_id"]).strip()
        tl = _tokens(name)
        best, score = None, 0
        for c in cams:
            if c["entity_id"] in used:
                continue
            s = len(tl & _tokens(c.get("name") or c["entity_id"]))
            if s > score:
                best, score = c, s
        k = _key(name)
        if k in seen:
            continue
        seen.add(k)
        d = {"key": k, "name": name, "unlock": lk["entity_id"]}
        if best is not None:
            d["camera"] = best["entity_id"]
            used.add(best["entity_id"])
        doors.append(d)
    return doors


def render_doors_yaml(doors: List[Dict[str, str]]) -> str:
    lines = ["# Von Homeward Einrichtung vorgeschlagen: unter homeward_doorbell: doors: einfügen und prüfen.",
             "# Reihenfolge = Reihenfolge für \"Nächste Tür\", die Wohnungstüren (ohne Kamera) nach hinten schieben.", "doors:"]
    for d in doors:
        lines.append("  - key: " + d["key"])
        lines.append("    name: \"%s\"" % d["name"].replace('"', "'"))
        if d.get("camera"):
            lines.append("    camera: " + d["camera"])
        lines.append("    unlock: " + d["unlock"])
    return "\n".join(lines) + "\n"
