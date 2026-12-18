"""Pläne am Handy ändern: Änderungen liegen getrennt von der YAML-Datei und werden immer ganz geprüft."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, Optional

from .plans import OFF, Scheduler, parse_config

_NAME = re.compile(r"^[a-z0-9_]{1,30}$")


def merged(conf: Dict[str, Any], changes: Dict[str, Any]) -> Dict[str, Any]:
    raw = copy.deepcopy(conf)
    for area, plans in (changes or {}).items():
        if area not in raw.get("areas", {}):
            continue
        for name, entry in plans.items():
            if entry is None:
                raw["areas"][area]["plans"].pop(name, None)
            else:
                raw["areas"][area]["plans"][name] = copy.deepcopy(entry)
    return raw


class Editor:
    def __init__(self, conf: Dict[str, Any], changes: Optional[Dict[str, Any]] = None, selection: Optional[Dict[str, str]] = None):
        self.conf = conf
        self.changes = copy.deepcopy(changes or {})
        try:
            rt = parse_config(merged(conf, self.changes))
        except ValueError:            # YAML wurde geändert und passt nicht mehr zu den Handy-Änderungen
            self.changes, rt = {}, parse_config(conf)
        self.scheduler = Scheduler(rt, selection)

    def _apply(self, area: str, name: str, entry) -> None:
        trial = copy.deepcopy(self.changes)
        trial.setdefault(area, {})[name] = entry
        rt = parse_config(merged(self.conf, trial))      # prüft alles; bei Fehler bleibt alles wie es war
        self.changes, old = trial, self.scheduler.selection
        self.scheduler = Scheduler(rt, old)

    def _plan(self, area: str, name: str) -> Dict[str, Any]:
        raw = merged(self.conf, self.changes)
        if area not in raw["areas"] or name not in raw["areas"][area]["plans"]:
            raise ValueError("Bereich oder Plan unbekannt: %s / %s" % (area, name))
        return dict(raw["areas"][area]["plans"][name] or {})

    def set_room(self, area: str, plan: str, room: str, points) -> None:
        entry = self._plan(area, plan)
        entry[room] = points
        self._apply(area, plan, entry)

    def new_plan(self, area: str, name: str, based_on: str) -> None:
        name = str(name or "").strip().lower()
        for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), (" ", "_")):
            name = name.replace(a, b)
        if not _NAME.match(name) or name == OFF:
            raise ValueError("Name bitte nur mit Buchstaben, Ziffern und Leerzeichen")
        self._plan(area, based_on)
        if name in merged(self.conf, self.changes)["areas"][area]["plans"]:
            raise ValueError("Diesen Plan gibt es schon")
        self._apply(area, name, {"based_on": based_on})

    def delete_plan(self, area: str, plan: str) -> None:
        self._plan(area, plan)
        try:
            self._apply(area, plan, None)
        except ValueError as err:
            raise ValueError("Der Plan wird noch gebraucht (Kombination oder ein anderer Plan baut darauf auf)") from err

    def view(self) -> Dict[str, Any]:
        def show(points):
            return [["%02d:%02d" % divmod(m, 60), t] for m, t in points]
        areas = {}
        for key, area in self.scheduler.rt["areas"].items():
            areas[key] = {"rooms": list(area["rooms"]), "selected": self.scheduler.selection[key],
                          "plans": {n: {r: {d: show(p) for d, p in days.items()} for r, days in plan.items()}
                                    for n, plan in area["plans"].items()}}
        return {"areas": areas, "combinations": list(self.scheduler.rt["combinations"])}
