"""Homeward Einrichtung: Geräte erkennen, sortieren und Apple-Bridges anlegen.

Dienste:
  homeward_setup.scan        liest alle Geräte, sortiert sie (Licht, Rollläden, Heizung ...), plant je Gruppe
                             eine Apple-Bridge (unter 150 Geräte), erkennt UniFi und schlägt Klingel-Türen vor.
  homeward_setup.import_ets  macht aus dem ETS-Export der Gruppenadressen die KNX-Geräte.
Seite: /homeward_setup/  (Bericht, Homey-Adresse als QR-Code). Es werden nie Schlüssel gespeichert oder gezeigt.
Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import hmac
import html
import io
import logging
import os
from typing import Any, Dict, List

from .scan import build_knx, build_scan

DOMAIN = "homeward_setup"
_LOGGER = logging.getLogger(__name__)


def records_from_registry(registry) -> List[Dict[str, Any]]:
    out = []
    for e in registry.entities.values():
        out.append({"entity_id": e.entity_id, "platform": e.platform,
                    "device_class": e.device_class or e.original_device_class or "",
                    "name": e.name or e.original_name or "", "disabled": bool(e.disabled_by)})
    return out


def target_dir(config_dir: str) -> str:
    pk = os.path.join(config_dir, "packages")
    return pk if os.path.isdir(pk) else os.path.join(config_dir, "homeward")


def write_files(config_dir: str, files: Dict[str, str]) -> List[str]:
    d = target_dir(config_dir)
    os.makedirs(d, exist_ok=True)
    paths = []
    for name, text in files.items():
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        paths.append(p)
    return paths


def qr_svg(text: str) -> str:
    try:
        import pyqrcode  # kommt mit der HomeKit-Integration
        buf = io.BytesIO()
        pyqrcode.create(text).svg(buf, scale=5, xmldecl=False)
        return buf.getvalue().decode("utf-8")
    except Exception:  # noqa: BLE001
        return ""


def secret_ok(expected: str, given) -> bool:
    return len(expected) >= 16 and hmac.compare_digest(str(given or "").encode(), expected.encode())


def page_html(state: Dict[str, Any], base_url: str) -> str:
    rep = html.escape(state.get("report") or "Noch kein Durchlauf. Dienst homeward_setup.scan starten.")
    knx = html.escape(state.get("knx_report") or "")
    qr = qr_svg(base_url) if base_url else ""
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Homeward Einrichtung</title><body style='font-family:system-ui;max-width:760px;margin:20px auto;padding:0 14px'>"
            "<h1>Homeward Einrichtung</h1><h2>Geräte und Bridges</h2><pre style='white-space:pre-wrap'>" + rep + "</pre>"
            + ("<h2>KNX</h2><pre style='white-space:pre-wrap'>" + knx + "</pre>" if knx else "")
            + "<h2>Homey verbinden</h2><p>In der Homeward-App in Homey diese Adresse eintragen. Den Zugriffsschlüssel erzeugst du in Home Assistant unter deinem Profil (Langlebiges Zugriffstoken); er wird hier nie gezeigt.</p>"
            + "<p><b>" + html.escape(base_url or "Adresse unbekannt") + "</b></p>" + (qr or "")
            + "</body>")


async def async_setup(hass, config) -> bool:  # pragma: no cover - braucht Home Assistant
    from homeassistant.helpers import entity_registry as er
    from homeassistant.components.http import HomeAssistantView

    state: Dict[str, Any] = {}
    cfg = (config.get(DOMAIN) or {}) if isinstance(config, dict) else {}
    limit = int(cfg.get("limit", 140))

    def _notify(title: str, text: str) -> None:
        hass.async_create_task(hass.services.async_call("persistent_notification", "create",
                               {"title": title, "message": text, "notification_id": "homeward_setup_" + title}))

    async def scan(call) -> None:
        res = build_scan(records_from_registry(er.async_get(hass)), limit)
        paths = await hass.async_add_executor_job(write_files, hass.config.config_dir, res["files"])
        state["report"] = res["report"]
        _notify("Homeward Einrichtung", res["report"] + "\n\nDateien: " + ", ".join(paths) +
                "\n\nHome Assistant neu starten, dann erscheint je Bridge ein Code zum Scannen in der Home-App.")

    async def import_ets(call) -> None:
        path = call.data.get("path") or hass.config.path("homeward", "ets.csv")
        if not hass.config.is_allowed_path(path):
            raise ValueError("Pfad nicht erlaubt: die ETS-Datei muss im Ordner homeward der Konfiguration liegen")
        text = await hass.async_add_executor_job(lambda: open(path, encoding="utf-8-sig").read())
        res = build_knx(text)
        paths = await hass.async_add_executor_job(write_files, hass.config.config_dir, res["files"])
        state["knx_report"] = res["report"]
        _notify("Homeward KNX", res["report"] + ("\n\nDateien: " + ", ".join(paths) if paths else ""))

    page_secret = str(cfg.get("page_secret") or "")

    class SetupView(HomeAssistantView):
        url = "/homeward_setup/"
        name = "homeward_setup"
        requires_auth = False   # ein Browser schickt kein Zugriffstoken mit: dafür das Seiten-Geheimwort

        async def get(self, request):
            from aiohttp import web
            if not secret_ok(page_secret, request.query.get("secret")):
                return web.Response(status=401)
            base = ""
            try:
                from homeassistant.helpers.network import get_url
                base = get_url(hass, prefer_external=False)
            except Exception:  # noqa: BLE001
                pass
            return web.Response(text=page_html(state, base), content_type="text/html")

    hass.services.async_register(DOMAIN, "scan", scan)
    hass.services.async_register(DOMAIN, "import_ets", import_ets)
    if len(page_secret) >= 16:
        hass.http.register_view(SetupView())
    else:
        _LOGGER.info("Homeward Einrichtung: ohne page_secret (mindestens 16 Zeichen) gibt es keine Seite, der Bericht steht in den Benachrichtigungen")
    return True
