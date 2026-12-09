'use strict';

/*
 * Holt in festem Abstand alle Zustände von Home Assistant (eine einzige Abfrage
 * für alle Geräte) und verteilt sie an die angemeldeten Homey-Geräte.
 * Ohne angemeldetes Gerät wird nichts abgefragt.
 */

const { HaError } = require('./ha-client');

class HaLink {
  constructor({ getClient, intervalMs = 5000, log = () => {}, failuresBeforeError = 3 } = {}) {
    this.getClient = getClient;
    this.intervalMs = intervalMs;
    this.log = log;
    this.failuresBeforeError = failuresBeforeError;
    this.subs = new Map(); // entityId -> Set(callback)
    this.failures = 0;
    this._timer = null;
    this._running = null;
    this._stopped = false;
  }

  register(entityId, callback) {
    if (!this.subs.has(entityId)) this.subs.set(entityId, new Set());
    this.subs.get(entityId).add(callback);
    this._stopped = false;
    this._schedule();
    return () => {
      const set = this.subs.get(entityId);
      if (!set) return;
      set.delete(callback);
      if (!set.size) this.subs.delete(entityId);
      if (!this.subs.size) this._clearTimer();
    };
  }

  setInterval(ms) {
    this.intervalMs = ms;
  }

  /** Nach geänderten Einstellungen neu starten. */
  reconfigure() {
    this.failures = 0;
    this._clearTimer();
    if (this.subs.size) {
      this.refresh().catch(() => {}).finally(() => this._schedule());
    }
  }

  stop() {
    this._stopped = true;
    this._clearTimer();
  }

  refresh() {
    if (this._running) return this._running;
    this._running = this._poll().finally(() => { this._running = null; });
    return this._running;
  }

  async _poll() {
    if (!this.subs.size) return;
    let client = null;
    try {
      client = this.getClient();
    } catch (err) {
      this._fail(err);
      return;
    }
    if (!client) {
      this._fail(new HaError('Home Assistant ist in der App noch nicht eingerichtet.'), true);
      return;
    }
    let states;
    try {
      states = await client.getStates();
    } catch (err) {
      this._fail(err);
      return;
    }
    this.failures = 0;
    const byId = new Map();
    for (const s of states) if (s && s.entity_id) byId.set(s.entity_id, s);
    for (const [entityId, callbacks] of this.subs) {
      const state = byId.get(entityId) || null;
      const err = state ? null : new HaError('Eintrag in Home Assistant nicht gefunden: ' + entityId);
      for (const cb of callbacks) this._call(cb, state, err);
    }
  }

  _fail(err, immediate) {
    this.failures += 1;
    this.log('Abfrage fehlgeschlagen (' + this.failures + '): ' + (err && err.message));
    if (immediate || this.failures >= this.failuresBeforeError) {
      for (const callbacks of this.subs.values()) for (const cb of callbacks) this._call(cb, null, err);
    }
  }

  _call(cb, state, err) {
    try {
      cb(state, err);
    } catch (e) {
      this.log('Fehler im Gerät: ' + (e && e.message));
    }
  }

  _schedule() {
    if (this._stopped || this._timer || !this.subs.size) return;
    this._timer = setTimeout(async () => {
      this._timer = null;
      try { await this.refresh(); } catch (e) { /* schon behandelt */ }
      this._schedule();
    }, this.intervalMs);
    if (this._timer && this._timer.unref) this._timer.unref();
  }

  _clearTimer() {
    if (this._timer) clearTimeout(this._timer);
    this._timer = null;
  }
}

module.exports = { HaLink };
