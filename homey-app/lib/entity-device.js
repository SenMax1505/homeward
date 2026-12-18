'use strict';

const Homey = require('homey');
const { readCapabilities, commandFor, isUnavailable, domainOf } = require('./mapping');

/** Ein Homey-Gerät = ein Eintrag aus Home Assistant. */
class EntityDevice extends Homey.Device {
  async onInit() {
    this.entityId = this.getData().id;
    this.source = this.getData().source || 'own';
    this._lastState = null;
    this._unregister = null;

    for (const capability of this.getCapabilities()) {
      this.registerCapabilityListener(capability, async value => this._send(capability, value));
    }

    if (domainOf(this.entityId) === 'camera') await this._initCamera();

    const link = this._link();
    this._unregister = link.register(this.entityId, (state, err) => this._onState(state, err));
    link.refresh().catch(() => {});
  }

  _link() {
    const app = this.homey.app;
    return app.getLink ? app.getLink(this.source) : app.link;
  }

  async onDeleted() {
    if (this._unregister) this._unregister();
    this._unregister = null;
  }

  async onUninit() {
    if (this._unregister) this._unregister();
    this._unregister = null;
  }

  async _initCamera() {
    try {
      const image = await this.homey.images.createImage();
      image.setStream(async stream => {
        const client = this.homey.app.getClient(this.source);
        if (!client) throw new Error('Home Assistant ist in der App noch nicht eingerichtet.');
        const bytes = await client.getImage(this.entityId);
        stream.end(bytes);
      });
      await this.setCameraImage('snapshot', this.getName(), image);
      this._image = image;
    } catch (err) {
      this.error('Kamerabild nicht eingerichtet', err && err.message);
    }
  }

  _onEvent(state) {
    // Ein Ereignis ist neu, wenn sich sein Zeitstempel ändert. Der erste Wert ist nur der Ausgangspunkt.
    const key = state.state;
    if (this._eventKey === undefined) {
      this._eventKey = key;
      this.setCapabilityValue('alarm_generic', false).catch(() => {});
      return;
    }
    if (key === this._eventKey) return;
    this._eventKey = key;
    this._triggerFlow(state);
    this.setCapabilityValue('alarm_generic', true).catch(() => {});
    if (this._pulse) this.homey.clearTimeout(this._pulse);
    this._pulse = this.homey.setTimeout(() => {
      this._pulse = null;
      this.setCapabilityValue('alarm_generic', false).catch(() => {});
    }, 10000);
  }

  /** Homey-Ablauf "Taste wurde gedrückt" auslösen, Art = kurz, lang, doppelt (aus Home Assistant). */
  _triggerFlow(state) {
    const kind = String((state.attributes && state.attributes.event_type) || 'gedrückt');
    const names = { press: 'kurz', short_press: 'kurz', single: 'kurz', long_press: 'lang', long: 'lang', double_press: 'doppelt', double: 'doppelt' };
    const flow = this.homey.flow;
    if (!flow || !flow.getDeviceTriggerCard) return;
    flow.getDeviceTriggerCard('ha_event').trigger(this, { art: names[kind] || kind }, {}).catch(() => {});
  }

  _onState(state, err) {
    if (err || !state) {
      this.setUnavailable((err && err.message) || 'Keine Verbindung zu Home Assistant').catch(() => {});
      return;
    }
    if (domainOf(this.entityId) === 'event' && state.state !== 'unavailable') {
      this.setAvailable().catch(() => {});
      this._onEvent(state);
      return;
    }
    if (isUnavailable(state)) {
      this.setUnavailable('In Home Assistant nicht verfügbar').catch(() => {});
      return;
    }
    this._lastState = state;
    this.setAvailable().catch(() => {});
    const values = readCapabilities(state);
    for (const [capability, value] of Object.entries(values)) {
      if (!this.hasCapability(capability)) continue;
      this.setCapabilityValue(capability, value).catch(e => this.error('Wert setzen fehlgeschlagen', capability, e.message));
    }
  }

  async _send(capability, value) {
    const has = (c) => (this.hasCapability && this.hasCapability(c) ? this.getCapabilityValue(c) : undefined);
    const command = commandFor(this.entityId, capability, value, {
      light_hue: has('light_hue'), light_saturation: has('light_saturation'),
      attributes: (this._lastState && this._lastState.attributes) || {},
    });
    if (!command) throw new Error('Nur Anzeige: dieses Gerät lässt sich in Homey nicht schalten.');
    const client = this.homey.app.getClient(this.source);
    if (!client) throw new Error('Home Assistant ist in der App noch nicht eingerichtet.');
    await client.callAction(command.domain, command.action, command.data);
    // Zustand sofort nachladen statt bis zur nächsten Abfrage zu warten
    this._link().refresh().catch(() => {});
  }
}

module.exports = { EntityDevice };
