"""Ersatz für Home Assistant, nur für die Tests."""


class FakeState:
    def __init__(self, entity_id, state, attributes=None):
        self.entity_id = entity_id
        self.state = state
        self.attributes = attributes or {}


class FakeStates:
    def __init__(self):
        self.items = {}

    def get(self, entity_id):
        return self.items.get(entity_id)

    def async_set(self, entity_id, state, attributes=None):
        self.items[entity_id] = FakeState(entity_id, str(state), attributes)


class FakeServices:
    def __init__(self, hass):
        self.hass = hass

    async def async_call(self, domain, service, data, blocking=False, return_response=False):
        if self.hass.fail:
            raise RuntimeError("Aktion fehlgeschlagen")
        self.hass.calls.append((domain, service, dict(data), blocking))
        if return_response:
            r = self.hass.responses.get((domain, service))
            if isinstance(r, Exception):
                raise r
            return r
        # sehr einfache Wirkung auf die Zustände, damit Folgedurchläufe sinnvoll sind
        eid = data.get("entity_id")
        st = self.hass.states.get(eid)
        if st is None:
            return
        if domain == "climate" and service == "set_temperature":
            st.attributes["temperature"] = data["temperature"]
        elif domain == "number" and service == "set_value":
            st.state = str(data["value"])
        elif domain == "switch":
            st.state = "on" if service == "turn_on" else "off"


class FakeHass:
    def __init__(self, fail=False):
        self.states = FakeStates()
        self.services = FakeServices(self)
        self.calls = []
        self.fail = fail
        self.responses = {}

    def set(self, entity_id, state, attributes=None):
        self.states.async_set(entity_id, state, attributes)
        # async_set macht den Zustand zu Text, Zahlen sollen als Text ankommen wie in Home Assistant
