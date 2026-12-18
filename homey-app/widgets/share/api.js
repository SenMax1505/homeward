'use strict';

/* Welche Geräte in welchem System erscheinen; was nie weitergegeben wird, prüft Home Assistant. */
function own(homey) {
  const client = homey.app.getClient('own');
  if (!client) throw new Error('Home Assistant ist noch nicht eingerichtet.');
  return client;
}

module.exports = {
  async list({ homey }) {
    return own(homey).share('get', {});
  },
  async change({ homey, body }) {
    const client = own(homey);
    await client.share('set', { entity: body && body.entity, systems: body && body.systems });
    return client.share('get', {});
  },
};
