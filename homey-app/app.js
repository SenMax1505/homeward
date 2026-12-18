'use strict';

const Homey = require('homey');
const { HaClient } = require('./lib/ha-client');
const { HaLink } = require('./lib/link');

const WATCHED = ['ha_url', 'ha_token', 'house_url', 'house_token', 'poll_seconds'];
/* Zwei Quellen: 'own' = Home Assistant der eigenen Wohnung, 'house' = gemeinsamer Home Assistant des Hauses. */
const SOURCES = { own: ['ha_url', 'ha_token'], house: ['house_url', 'house_token'] };

class HassBridgeApp extends Homey.App {
  async onInit() {
    this.links = {};
    for (const source of Object.keys(SOURCES)) {
      this.links[source] = new HaLink({
        getClient: () => this.getClient(source),
        intervalMs: this.pollMs(),
        log: (...a) => this.log('[' + source + ']', ...a),
      });
    }
    this.link = this.links.own;   // alte Geräte ohne Quelle

    this.homey.settings.on('set', key => {
      if (!WATCHED.includes(key)) return;
      for (const l of Object.values(this.links)) {
        l.setInterval(this.pollMs());
        l.reconfigure();
      }
    });

    if (this.homey.flow && this.homey.flow.getActionCard) {
      this.homey.flow.getActionCard('guest_code').registerRunListener((args) => this.createGuestCode(args));
    }

    this.log('Homeward gestartet');
  }

  /** Flow-Karte: zeitlich begrenzter Code für ausgewählte Türen der eigenen Wohnung. */
  async createGuestCode(args) {
    const client = this.getClient('own');
    if (!client) throw new Error('Home Assistant ist noch nicht eingerichtet.');
    const guest = await client.createGuest(args);
    return { code: guest.pin };
  }

  async onUninit() {
    for (const l of Object.values(this.links || {})) l.stop();
  }

  pollMs() {
    const s = Number(this.homey.settings.get('poll_seconds'));
    const seconds = Number.isFinite(s) && s > 0 ? Math.min(60, Math.max(2, s)) : 5;
    return seconds * 1000;
  }

  /** Liefert einen Client für 'own' oder 'house' oder null, wenn noch nichts eingetragen ist. */
  getClient(source = 'own') {
    const keys = SOURCES[source];
    if (!keys) return null;
    const url = this.homey.settings.get(keys[0]);
    const token = this.homey.settings.get(keys[1]);
    if (!url || !token) return null;
    return new HaClient({ url, token });
  }

  getLink(source = 'own') {
    return this.links[source] || this.links.own;
  }

  /** Eingerichtete Quellen, für die Geräteauswahl. */
  sources() {
    return Object.keys(SOURCES).filter((s) => this.getClient(s));
  }
}

HassBridgeApp.SOURCES = SOURCES;
module.exports = HassBridgeApp;
