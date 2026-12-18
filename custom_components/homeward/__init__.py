"""Homeward: Home Assistant als Zentrale fuer Apple Home und Homey (ein Baustein mit mehreren Teilen).

Einstellung in der configuration.yaml oder in einem Paket, jeder Teil nur wenn er gebraucht wird:

homeward:
  doorbell: {...}   # Klingel
  intercom: {...}   # Sprechen mit der Tuer
  tv: {...}         # Fernsehen im Browser
  bticino: {...}    # BTicino ueber die Netatmo-Cloud
  energy: {...}     # Laden mit Sonnenstrom
  heating: {...}    # Heizplaene
  pool: {...}       # Pool
  setup: {...}      # Einrichtung: Geraete sortieren, Apple-Bridges, KNX aus der ETS
  access: {...}     # Gaeste-Code fuer UniFi Access
  garden: {...}     # Garten: Giessen und Maehroboter
  heatplans: {...}  # Heizplaene je Bereich
  timers: {...}     # Zeitschaltuhr
  sirens: {...}     # Haus-Alarm
  share: {}         # Systeme
  app: {}           # Verwaltungs-App in Home Assistant

Nicht mit echten Geraeten getestet.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any, Awaitable, Callable, Dict, List

DOMAIN = "homeward"
SECTIONS: List[str] = ["doorbell", "intercom", "tv", "bticino", "energy", "heating", "pool", "setup", "access", "garden", "heatplans", "timers", "sirens", "share", "app"]
_LOGGER = logging.getLogger(__name__)

try:  # in Home Assistant vorhanden; in den Tests ohne Home Assistant nicht noetig
    import voluptuous as vol
except ImportError:  # pragma: no cover
    vol = None

CONFIG_SCHEMA = (
    vol.Schema({DOMAIN: vol.Schema({vol.Optional(k): vol.Any(dict, None) for k in SECTIONS})}, extra=vol.ALLOW_EXTRA)
    if vol is not None else None
)


async def setup_sections(hass, conf: Dict[str, Any], load: Callable[[str], Awaitable[Any]]) -> bool:
    """Startet jeden eingetragenen Teil. `load(name)` liefert das Modul des Teils."""
    ok = True
    for key in conf:
        if key not in SECTIONS:
            _LOGGER.warning("homeward: unbekannter Teil '%s' (erlaubt: %s)", key, ", ".join(SECTIONS))
    for key in SECTIONS:
        if key not in conf:
            continue
        try:
            mod = await load(key)
            res = await mod.async_setup(hass, {mod.DOMAIN: conf[key] if conf[key] is not None else {}})
            ok = ok and bool(res)
        except Exception:  # noqa: BLE001 - ein kaputter Teil soll die anderen nicht stoppen
            _LOGGER.exception("homeward: Teil '%s' konnte nicht gestartet werden", key)
            ok = False
    return ok


async def async_setup(hass, config) -> bool:  # pragma: no cover - braucht Home Assistant
    conf = config.get(DOMAIN)
    if not isinstance(conf, dict):
        return True

    async def load(key: str):
        return await hass.async_add_import_executor_job(importlib.import_module, f"{__name__}.{key}")

    return await setup_sections(hass, conf, load)
