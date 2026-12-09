'use strict';

const Homey = require('homey');
const { poll } = require('../../lib/heliotherm');

class HeliothermDriver extends Homey.Driver {
  async onPair(session) {
    let conn = null;
    session.setHandler('connect', async data => {
      const c = { host: String(data.host || '').trim(), port: Number(data.port) || 502, unit: Number(data.unit) || 1, timeoutMs: 10000 };
      if (!/^[A-Za-z0-9.\-]+$/.test(c.host)) throw new Error('Adresse ungültig.');
      await poll(c, 0);                 // Verbindung und Register prüfen
      conn = c;
      return true;
    });
    session.setHandler('list_devices', async () => {
      if (!conn) throw new Error('Bitte zuerst Adresse eingeben.');
      return [{
        name: 'Heliotherm Wärmepumpe',
        data: { id: 'heliotherm-' + conn.host + '-' + conn.unit },
        store: { host: conn.host, port: conn.port, unit: conn.unit },
      }];
    });
  }
}

module.exports = HeliothermDriver;
