'use strict';

/* Zeitschaltuhr der eigenen Wohnung; freigegebene Geräte und Grenzen prüft Home Assistant. */
function own(homey) {
  const client = homey.app.getClient('own');
  if (!client) throw new Error('Home Assistant ist noch nicht eingerichtet.');
  return client;
}

module.exports = {
  async list({ homey }) {
    return own(homey).timers('get', {});
  },
  async change({ homey, body }) {
    const client = own(homey);
    await client.timers(String((body && body.service) || ''), (body && body.data) || {});
    return client.timers('get', {});
  },
};
