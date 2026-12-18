"""Homeward App: eigener Menüpunkt in Home Assistant, nur zum Verwalten (nichts wird von Hand geschaltet).

Einstellung: homeward: app: {}
Die Seiten rufen Home Assistant mit der Anmeldung der Benutzerin auf; die Dateien selbst enthalten keine Daten.
Nicht in einem echten Home Assistant getestet.
"""

from __future__ import annotations

import os

DOMAIN = "homeward_app"
WWW = os.path.join(os.path.dirname(__file__), "www")
URL = "/homeward_app"


async def async_setup(hass, config) -> bool:
    if config.get(DOMAIN) is None:
        return True
    from homeassistant.components.http import StaticPathConfig
    from homeassistant.components.panel_custom import async_register_panel

    await hass.http.async_register_static_paths([StaticPathConfig(URL, WWW, False)])
    await async_register_panel(hass, frontend_url_path="homeward", webcomponent_name="homeward-panel",
                               sidebar_title="Homeward", sidebar_icon="mdi:home-heart",
                               module_url=URL + "/panel.js", require_admin=True)
    return True
