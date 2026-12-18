'use strict';

module.exports = {
  /** Zutritte der letzten 7 Tage an den eigenen Türen (schon in Home Assistant gefiltert). */
  async history({ homey }) {
    const client = homey.app.getClient('own');
    if (!client) throw new Error('Home Assistant ist noch nicht eingerichtet.');
    const { entries } = await client.access('history', { days: 7 });
    return (entries || []).slice(0, 30);
  },
};
