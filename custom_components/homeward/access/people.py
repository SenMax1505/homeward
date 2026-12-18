"""Personen der eigenen Wohnung (Türen, PIN, NFC-Karte) und der gefilterte Zutrittsverlauf.

Fingerabdruck und Gesicht gibt die UniFi-Schnittstelle nicht frei: die werden in der UniFi-App dazugegeben.
Nicht an einer echten Anlage getestet.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List

from .guests import BASE, _ID, AccessError, Guests

OTHER, UNKNOWN = "Jemand anderes", "Unbekannt"
# Womit geöffnet wurde. Die Bezeichnungen im Protokoll sind nicht an einer echten Anlage geprüft.
HOW = {"NFC": "Karte", "PIN_CODE": "PIN", "FACE": "Gesicht", "FINGERPRINT": "Finger", "MOBILE_UNLOCK": "Handy",
       "MOBILE_TAP": "Handy", "MOBILE_BUTTON": "Handy", "REMOTE_THROUGH_UAH": "App", "TOUCH_PASS": "Touch Pass"}


class People(Guests):
    see_all = False   # True: alle Personen aus UniFi abgleichen und im Verlauf mit Namen zeigen

    async def directory(self) -> List[Dict[str, Any]]:
        """Personenliste für die Anzeige. Ändern lassen sich immer nur die eigenen (own)."""
        if not self.see_all:
            return [dict(p, own=True) for p in await self.persons()]
        rows = await self.request("GET", BASE + "/users?page_size=200", None) or []
        return [{"id": u.get("id"), "name": (str(u.get("first_name") or "") + " " + str(u.get("last_name") or "")).strip(),
                 "status": u.get("status"), "first": u.get("first_name"), "last": "" if u.get("last_name") == "-" else u.get("last_name"),
                 "own": str(u.get("employee_number") or "").startswith(self.person_prefix)}
                for u in rows if u.get("status") != "DEACTIVATED"]

    @property
    def person_prefix(self) -> str:
        return "hw:" + self.owner + ":"

    async def persons(self) -> List[Dict[str, Any]]:
        rows = await self.request("GET", BASE + "/users?page_size=200", None) or []
        return [{"id": u.get("id"), "name": (str(u.get("first_name") or "") + " " + str(u.get("last_name") or "")).strip(),
                 "status": u.get("status")}
                for u in rows if str(u.get("employee_number") or "").startswith(self.person_prefix)]

    async def _own(self, person_id: str) -> str:
        if not _ID.match(str(person_id or "")) or person_id not in {p["id"] for p in await self.persons()}:
            raise AccessError("Diese Person gibt es nicht oder sie gehört einer anderen Wohnung")
        return person_id

    async def with_doors(self) -> List[Dict[str, Any]]:
        """Wie directory, dazu bei eigenen Personen die Türen und die Namensteile zum Bearbeiten."""
        people = await self.directory()
        door_names = {v: k for k, v in (await self.doors()).items()}
        policies = await self.request("GET", BASE + "/access_policies", None) or []
        by_name = {p.get("name"): p for p in policies}
        for person in people:
            if person["own"]:
                rule = by_name.get("homeward %s %s" % (self.owner, str(person["id"])[:8])) or {}
                person["doors"] = [door_names[r["id"]] for r in rule.get("resource") or [] if r.get("id") in door_names]
        return people

    async def update_person(self, person_id: str, first: str, last: str, doors: List[str]) -> None:
        uid = await self._own(person_id)
        first, last = " ".join(str(first or "").split())[:40], " ".join(str(last or "").split())[:40]
        if not first:
            raise AccessError("Vorname fehlt")
        await self._door_ids(doors)          # zuerst prüfen, dann ändern
        await self.request("PUT", BASE + "/users/" + uid, {"first_name": first, "last_name": last or "-"})
        await self._assign(uid, doors)

    async def create_person(self, first: str, last: str, doors: List[str]) -> Dict[str, Any]:
        first, last = " ".join(str(first or "").split())[:40], " ".join(str(last or "").split())[:40]
        if not first:
            raise AccessError("Vorname fehlt")
        await self._door_ids(doors)          # zuerst prüfen, dann anlegen
        user = await self.request("POST", BASE + "/users", {
            "first_name": first, "last_name": last or "-", "employee_number": self.person_prefix + uuid.uuid4().hex[:8]})
        uid = str((user or {}).get("id") or "")
        if not _ID.match(uid):
            raise AccessError("UniFi hat keine Person angelegt")
        await self._assign(uid, doors)
        return {"id": uid, "name": (first + " " + last).strip()}

    async def _door_ids(self, doors: List[str]) -> List[str]:
        have = {k.lower(): v for k, v in (await self.doors()).items()}
        wanted = [str(d).strip().lower() for d in doors if str(d).strip()]
        if not wanted:
            raise AccessError("Keine Tür gewählt")
        bad = [d for d in wanted if d not in have]
        if bad:
            raise AccessError("Diese Tür gehört nicht zu eurer Wohnung oder gibt es nicht: " + ", ".join(bad))
        return [have[d] for d in wanted]

    async def _assign(self, uid: str, doors: List[str]) -> None:
        ids = await self._door_ids(doors)
        schedules = await self.request("GET", BASE + "/access_policies/schedules", None) or []
        always = next((s for s in schedules if s.get("is_default")), None)
        if not always:
            raise AccessError("In UniFi gibt es keinen Standard-Zeitplan")
        name = "homeward %s %s" % (self.owner, uid[:8])
        body = {"name": name, "schedule_id": always["id"], "resource": [{"type": "door", "id": i} for i in ids]}
        policies = await self.request("GET", BASE + "/access_policies", None) or []
        policy = next((p for p in policies if p.get("name") == name), None)
        if policy:
            await self.request("PUT", BASE + "/access_policies/" + policy["id"], body)
            pid = policy["id"]
        else:
            pid = str((await self.request("POST", BASE + "/access_policies", body) or {}).get("id") or "")
        if not _ID.match(pid):
            raise AccessError("UniFi hat keine Zutrittsregel angelegt")
        await self.request("PUT", BASE + "/users/%s/access_policies" % uid, {"access_policy_ids": [pid]})

    async def set_doors(self, person_id: str, doors: List[str]) -> None:
        await self._assign(await self._own(person_id), doors)

    async def set_pin(self, person_id: str) -> str:
        uid = await self._own(person_id)
        pin = str(await self.request("POST", BASE + "/credentials/pin_codes", {}) or "")
        if not pin.isdigit():
            raise AccessError("UniFi hat keinen Code geliefert")
        await self.request("PUT", BASE + "/users/%s/pin_codes" % uid, {"pin_code": pin})
        return pin

    async def start_card(self, person_id: str, reader_id: str) -> str:
        await self._own(person_id)
        if not str(reader_id or "").isalnum():
            raise AccessError("Kennung des Lesers fehlt")
        res = await self.request("POST", BASE + "/credentials/nfc_cards/sessions", {"device_id": reader_id, "reset_ua_card": False})
        return str((res or {}).get("session_id") or "")

    async def finish_card(self, person_id: str, session_id: str) -> None:
        uid = await self._own(person_id)
        if not _ID.match(str(session_id or "")):
            raise AccessError("Sitzung ungültig")
        res = await self.request("GET", BASE + "/credentials/nfc_cards/sessions/" + session_id, None)
        token = str((res or {}).get("token") or "")
        if not token.isalnum():
            raise AccessError("Noch keine Karte erkannt: Karte an den Leser halten")
        await self.request("PUT", BASE + "/users/%s/nfc_cards" % uid, {"token": token})

    async def invite_phone(self, person_id: str, email: str) -> None:
        """Einladung in die UniFi-Identity-App (Handy als Schlüssel). Schickt eine E-Mail an die Person."""
        uid = await self._own(person_id)
        email = str(email or "").strip()
        if len(email) > 120 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise AccessError("E-Mail-Adresse fehlt oder ist ungültig")
        await self.request("POST", BASE + "/users/identity/invitations", [{"user_id": uid, "email": email}])

    async def remove_person(self, person_id: str) -> None:
        uid = await self._own(person_id)
        await self.request("PUT", BASE + "/users/%s/access_policies" % uid, {"access_policy_ids": []})
        await self.request("PUT", BASE + "/users/" + uid, {"status": "DEACTIVATED"})

    async def history(self, days: float = 7) -> List[Dict[str, Any]]:
        """Nur Zutritte an den eigenen Türen; Namen nur für selbst angelegte Personen und Gäste (mit see_all: für alle)."""
        days = min(max(float(days), 0.1), 30)
        doors = {v: k for k, v in (await self.doors()).items()}
        names = {p["id"]: p["name"] for p in await self.directory()}
        names.update({g["id"]: str(g["name"]) + " (Gast)" for g in await self.list()})
        until = int(self.clock())
        data = await self.request("POST", BASE + "/system/logs?page_size=200&page_num=1",
                                  {"topic": "door_openings", "since": until - int(days * 86400), "until": until}) or {}
        out = []
        for hit in data.get("hits") or []:
            src = hit.get("_source") or {}
            door = next((doors[t.get("id")] for t in src.get("target") or []
                         if t.get("type") == "door" and t.get("id") in doors), None)
            if door is None:
                continue
            actor = str((src.get("actor") or {}).get("id") or "")
            shown = str((src.get("actor") or {}).get("display_name") or "") if self.see_all else ""
            who = names.get(actor) or shown or (OTHER if actor else UNKNOWN)
            method = str((src.get("authentication") or {}).get("credential_provider") or "")
            out.append({"time": hit.get("@timestamp"), "door": door, "who": who, "how": HOW.get(method, ""),
                        "ok": (src.get("event") or {}).get("result") == "ACCESS"})
        return out
