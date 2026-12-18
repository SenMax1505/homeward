'use strict';

/*
 * Flow-Karte "In Home Assistant hat sich etwas geändert": beobachtet nur die Einträge,
 * die in Abläufen wirklich gewählt sind. Ereignisse (event) zählen mit, weil sich ihr Zeitstempel ändert.
 */
const GONE = new Set(['unavailable', 'unknown']);

class ChangeWatcher {
  constructor({ link, onChange }) {
    this.link = link;
    this.onChange = onChange;
    this.watched = new Map(); // entityId -> { stop, last }
  }

  set(ids) {
    const wanted = new Set(ids.filter(Boolean));
    for (const [id, w] of this.watched) {
      if (!wanted.has(id)) {
        w.stop();
        this.watched.delete(id);
      }
    }
    for (const id of wanted) {
      if (this.watched.has(id)) continue;
      const entry = { last: undefined, stop: () => {} };
      this.watched.set(id, entry);
      entry.stop = this.link.register(id, (state) => this._state(id, entry, state));
    }
  }

  _state(id, entry, state) {
    if (!state || GONE.has(state.state)) return;
    const value = String(state.state);
    if (entry.last === undefined) {
      entry.last = value; // erster Wert ist nur der Ausgangspunkt
      return;
    }
    if (value === entry.last) return;
    const old = entry.last;
    entry.last = value;
    const name = String((state.attributes && state.attributes.friendly_name) || id);
    this.onChange(id, { name, old, new: value });
  }
}

module.exports = { ChangeWatcher };
