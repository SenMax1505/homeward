'use strict';

const Homey = require('homey');
const { poll } = require('../../lib/alpitronic');

class AlpitronicDriver extends Homey.Driver {
  async onPair(session) {
    let conn = null;
    session.setHandler('connect', async data => {
      const c = { host: String(data.host || '').trim(), port: Number(data.port) || 502, unit: Number(data.unit) || 1, connector: Math.min(4, Math.max(1, Number(data.connector) || 1)), timeoutMs: 10000 };
      if (!/^[A-Za-z0-9.\-]+$/.test(c.host)) throw new Error('Adresse ungültig.');
      await poll(c, c.connector);
      conn = c;
      return true;
    });
    session.setHandler('list_devices', async () => {
      if (!conn) throw new Error('Bitte zuerst Adresse eingeben.');
      return [{
        name: 'Alpitronic Hypercharger, Anschluss ' + conn.connector,
        data: { id: 'alpitronic-' + conn.host + '-' + conn.connector },
        store: { host: conn.host, port: conn.port, unit: conn.unit, connector: conn.connector },
      }];
    });
  }
}

module.exports = AlpitronicDriver;
