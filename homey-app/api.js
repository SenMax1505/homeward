'use strict';

const { HaClient } = require('./lib/ha-client');

module.exports = {
  /** Wird von der Einstellungsseite aufgerufen: prüft Adresse und Token. */
  async testConnection({ homey, body }) {
    try {
      const url = (body && body.url) || homey.settings.get('ha_url');
      const token = (body && body.token) || homey.settings.get('ha_token');
      const client = new HaClient({ url, token });
      const info = await client.ping();
      const states = await client.getStates();
      return { ok: true, version: info.version, entities: states.length };
    } catch (err) {
      return { ok: false, message: err && err.message ? err.message : 'Unbekannter Fehler' };
    }
  },
};
