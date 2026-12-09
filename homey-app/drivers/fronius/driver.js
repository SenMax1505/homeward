'use strict';

const Homey = require('homey');
const { poll, normalizeHost } = require('../../lib/fronius');

class FroniusDriver extends Homey.Driver {
  async onPair(session) {
    let host = null;
    session.setHandler('connect', async data => {
      const h = normalizeHost(data.host);
      await poll({ host: h });
      host = h;
      return true;
    });
    session.setHandler('list_devices', async () => {
      if (!host) throw new Error('Bitte zuerst Adresse eingeben.');
      return [{ name: 'Fronius Wechselrichter', data: { id: 'fronius-' + host }, store: { host } }];
    });
  }
}

module.exports = FroniusDriver;
