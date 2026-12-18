'use strict';

const Homey = require('homey');
const { HaClient } = require('./lib/ha-client');
const { HaLink } = require('./lib/link');
const { ChangeWatcher } = require('./lib/changes');
const { AlarmTracker, activeAlarms, openings } = require('./lib/alarms');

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
      this.homey.flow.getActionCard('person_create').registerRunListener((args) => this.createPerson(args));
      this.homey.flow.getActionCard('person_phone').registerRunListener((args) => this.invitePhone(args));
      this.homey.flow.getActionCard('person_pin').registerRunListener((args) => this.createPersonPin(args));
    }

    if (this.homey.flow && this.homey.flow.getTriggerCard) await this.setupChangeCard();
    if (this.homey.flow && this.homey.flow.getActionCard) this.setupTimerCard();
    if (this.homey.flow && this.homey.flow.getConditionCard) await this.setupAlarmCards();
    if (this.homey.flow && this.homey.flow.getActionCard) {
      this.homey.flow.getActionCard('ha_notify').registerRunListener(async (args) => {
        await this.ownClient().notify(args);
        return true;
      });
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

  ownClient() {
    const client = this.getClient('own');
    if (!client) throw new Error('Home Assistant ist noch nicht eingerichtet.');
    return client;
  }

  async createPerson(args) {
    await this.ownClient().access('create_person', { first_name: args.first_name, last_name: args.last_name, doors: args.doors });
    return true;
  }

  async findOwnPerson(name) {
    const wanted = String(name || '').trim().toLowerCase();
    const { persons } = await this.ownClient().access('list_persons');
    const found = persons.filter((p) => String(p.name).toLowerCase() === wanted);
    if (found.length !== 1) throw new Error(found.length ? 'Mehrere Personen mit diesem Namen.' : 'Diese Person habt ihr nicht angelegt.');
    return found[0];
  }

  async invitePhone(args) {
    const person = await this.findOwnPerson(args.name);
    await this.ownClient().access('invite_phone', { id: person.id, email: args.email });
    return true;
  }

  /** Neuer PIN-Code für eine selbst angelegte Person, gesucht nach dem Namen. */
  async createPersonPin(args) {
    const person = await this.findOwnPerson(args.name);
    const { pin } = await this.ownClient().access('set_pin', { id: person.id });
    return { code: pin };
  }

  async setupChangeCard() {
    const card = this.homey.flow.getTriggerCard('entity_changed');
    const watcher = new ChangeWatcher({
      link: this.links.own,
      onChange: (id, tokens) => card.trigger(tokens, { id }).catch(() => {}),
    });
    card.registerRunListener(async (args, state) => Boolean(args.entity && args.entity.id === state.id));
    card.registerArgumentAutocompleteListener('entity', async (query) => {
      const q = String(query || '').toLowerCase();
      const states = await this.ownClient().getStates();
      return states
        .map((s) => ({ id: s.entity_id, name: String((s.attributes && s.attributes.friendly_name) || s.entity_id), description: s.entity_id }))
        .filter((e) => (e.name + ' ' + e.id).toLowerCase().includes(q))
        .slice(0, 50);
    });
    const refresh = async () => {
      const rows = await card.getArgumentValues();
      watcher.set(rows.map((r) => r.entity && r.entity.id));
    };
    card.on('update', () => refresh().catch((e) => this.log(e.message)));
    await refresh().catch((e) => this.log(e.message));
  }

  setupTimerCard() {
    const card = this.homey.flow.getActionCard('on_for');
    card.registerArgumentAutocompleteListener('device', async (query) => {
      const q = String(query || '').toLowerCase();
      const { devices } = await this.ownClient().timers('get', {});
      return devices.map((d) => ({ id: d.entity, name: d.name, description: d.entity }))
        .filter((d) => (d.name + ' ' + d.id).toLowerCase().includes(q));
    });
    card.registerRunListener(async (args) => {
      await this.ownClient().timers('on_for', { entity: args.device && args.device.id, minutes: args.minutes });
      return true;
    });
  }

  /** Alarme: nur lesen. Abgefragt wird erst, wenn ein Ablauf die Karten benutzt. */
  async setupAlarmCards() {
    const match = (args, alarm) => args.kind === 'any' || args.kind === alarm.kind;
    const cards = ['alarm_started', 'alarm_ended'].map((id) => this.homey.flow.getTriggerCard(id));
    for (const card of cards) card.registerRunListener(async (args, state) => match(args, state));
    this.homey.flow.getConditionCard('alarm_active').registerRunListener(
      async (args) => activeAlarms(await this.ownClient().getStates()).some((a) => match(args, a)));
    this.homey.flow.getConditionCard('openings_open').registerRunListener(
      async () => openings(await this.ownClient().getStates()).length > 0);

    let tracker = new AlarmTracker();
    let used = false;
    let busy = false;
    const refresh = async () => {
      const rows = await Promise.all(cards.map((c) => c.getArgumentValues()));
      used = rows.some((r) => r.length > 0);
      if (!used) tracker = new AlarmTracker();
    };
    const poll = async () => {
      if (!used || busy) return;
      busy = true;
      try {
        const { started, ended } = tracker.update(await this.ownClient().getStates());
        for (const [card, list] of [[cards[0], started], [cards[1], ended]]) {
          for (const a of list) await card.trigger({ type: a.type, name: a.name }, { kind: a.kind });
        }
      } catch (e) {
        this.log('Alarm-Abfrage: ' + e.message);
      } finally {
        busy = false;
      }
    };
    for (const card of cards) card.on('update', () => refresh().catch((e) => this.log(e.message)));
    await refresh().catch((e) => this.log(e.message));
    this._alarmTimer = this.homey.setInterval(poll, 5000);
  }

  async onUninit() {
    if (this._alarmTimer) this.homey.clearInterval(this._alarmTimer);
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
