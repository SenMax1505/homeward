'use strict';

/* Heizpläne der eigenen Wohnung; geprüft wird in Home Assistant. */
function own(homey) {
  const client = homey.app.getClient('own');
  if (!client) throw new Error('Home Assistant ist noch nicht eingerichtet.');
  return client;
}

module.exports = {
  async plans({ homey }) {
    return own(homey).heatPlans('get', {});
  },
  async change({ homey, body }) {
    const client = own(homey);
    await client.heatPlans(String((body && body.service) || ''), (body && body.data) || {});
    return client.heatPlans('get', {});
  },
};
