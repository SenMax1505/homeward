"""Homeward Systeme: je Gerät wählen, wo es erscheint (Apple Home, Google Home, SmartThings).

Homeward setzt dafür nur Etiketten (homeward_apple, homeward_google, homeward_smartthings). Je System gibt es in
Home Assistant Matter Hub eine eigene Brücke, die genau ihr Etikett zeigt. Türschlösser, Alarmanlage und Sirenen
werden nie weitergegeben. Nicht an echten Systemen getestet.
"""

from __future__ import annotations

DOMAIN = "homeward_share"
SYSTEMS = ("apple", "google", "smartthings")
ALLOWED = ("light", "switch", "cover", "climate", "fan", "sensor", "binary_sensor", "media_player", "vacuum",
           "lawn_mower", "valve", "water_heater", "scene", "script", "input_boolean", "button")
PREFIX = "homeward_"


def allowed(entity_id: str) -> bool:
    return str(entity_id).split(".")[0] in ALLOWED


def new_labels(old, systems):
    """Fremde Etiketten bleiben; unsere werden auf die Auswahl gesetzt."""
    chosen = set(systems or [])
    if chosen - set(SYSTEMS):
        raise ValueError("Unbekanntes System: " + ", ".join(sorted(chosen - set(SYSTEMS))))
    return {l for l in old if l not in {PREFIX + s for s in SYSTEMS}} | {PREFIX + s for s in chosen}


def systems_of(labels):
    return [s for s in SYSTEMS if PREFIX + s in labels]


async def async_setup(hass, config) -> bool:
    if config.get(DOMAIN) is None:
        return True
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import label_registry as lr

    labels = lr.async_get(hass)
    for system in SYSTEMS:
        if labels.async_get_label_by_name(PREFIX + system) is None:
            labels.async_create(PREFIX + system)

    async def set_systems(call):
        entity_id = call.data.get("entity")
        registry = er.async_get(hass)
        entry = registry.async_get(entity_id)
        if entry is None or not allowed(entity_id):
            raise HomeAssistantError("Dieses Gerät kann nicht weitergegeben werden: " + str(entity_id))
        try:
            wanted = new_labels(entry.labels, call.data.get("systems"))
        except (ValueError, TypeError) as err:
            raise HomeAssistantError(str(err)) from err
        registry.async_update_entity(entity_id, labels=wanted)

    async def get(call):
        registry = er.async_get(hass)
        out = []
        for state in hass.states.async_all():
            entry = registry.async_get(state.entity_id)
            if entry is not None and allowed(state.entity_id):
                out.append({"entity": state.entity_id, "name": state.attributes.get("friendly_name") or state.entity_id,
                            "systems": systems_of(entry.labels)})
        return {"devices": sorted(out, key=lambda d: d["name"].lower())}

    hass.services.async_register(DOMAIN, "set", set_systems)
    hass.services.async_register(DOMAIN, "get", get, supports_response=SupportsResponse.ONLY)
    return True
