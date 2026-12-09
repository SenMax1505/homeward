'use strict';

const Homey = require('homey');
const { listDevices } = require('./mapping');

/** Geräte aus allen eingerichteten Home Assistants; die des Hauses tragen "Haus: " im Namen. */
async function listAll(sources, getClient, driverId) {
  const out = [];
  for (const source of sources) {
    const states = await getClient(source).getStates();
    for (const d of listDevices(states, driverId)) {
      d.data = { ...d.data, source };
      if (source === 'house') d.name = 'Haus: ' + d.name;
      out.push(d);
    }
  }
  return out;
}

/** Gemeinsamer Treiber: zeigt beim Hinzufügen die passenden Home-Assistant-Einträge. */
class EntityDriver extends Homey.Driver {
  async onInit() {
    this.log('Treiber ' + this.driverId() + ' bereit');
  }

  driverId() {
    return this.manifest && this.manifest.id ? this.manifest.id : 'entity';
  }

  async onPair(session) {
    session.setHandler('list_devices', async () => {
      const app = this.homey.app;
      const sources = app.sources ? app.sources() : (app.getClient() ? ['own'] : []);
      if (!sources.length) {
        throw new Error('Bitte zuerst in den App-Einstellungen Adresse und Token von Home Assistant eintragen.');
      }
      return listAll(sources, (s) => app.getClient(s), this.driverId());
    });
  }
}

module.exports = { EntityDriver, listAll };
