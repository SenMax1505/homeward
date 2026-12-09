"""Homeward Einrichtung: aus allen Geräten die fertigen Dateien und den Bericht machen (reine Logik)."""

from __future__ import annotations

from typing import Any, Dict, List

from . import classify, knx_ets, unifi


def build_scan(entities: List[Dict[str, Any]], limit: int = 140, base_port: int = 21200) -> Dict[str, Any]:
    sorted_ents = classify.sort_entities(entities)
    bridges = classify.plan_bridges(sorted_ents, limit, base_port)
    u = unifi.detect(entities)
    doors = unifi.suggest_doors(entities)
    files = {"homeward_bridges.yaml": classify.render_homekit_yaml(bridges)}
    if doors:
        files["homeward_tueren_vorschlag.yaml"] = unifi.render_doors_yaml(doors)
    lines = [classify.summary(sorted_ents, bridges), "", "UniFi:"]
    for p, label in unifi.PLATFORMS.items():
        n = u["found"][p]
        lines.append("- %s: %s" % (label, "%d Geräte gefunden" % n if n else "noch nicht eingebunden. So: " + unifi.HELP[p]))
    if doors:
        lines.append("%d Türen für die Klingel vorgeschlagen (Datei homeward_tueren_vorschlag.yaml)." % len(doors))
    return {"sorted": sorted_ents, "bridges": bridges, "unifi": u, "doors": doors, "files": files, "report": "\n".join(lines)}


def build_knx(csv_text: str) -> Dict[str, Any]:
    gas = knx_ets.parse_ets_csv(csv_text)
    res = knx_ets.build_devices(gas)
    files = {}
    if any(res["devices"].values()):
        files["homeward_knx.yaml"] = knx_ets.render_knx_yaml(res["devices"])
    return {"result": res, "files": files, "report": knx_ets.report(res)}
