'use strict';

/*
 * Sprechen über den Homey: das Handy schickt den Ton in kleinen Paketen an den Homey
 * (geht auch unterwegs über das Homey-Konto), der Homey reicht ihn im Haus an Home Assistant weiter.
 * Je Tür höchstens eine Verbindung; nach 3 s ohne Ton wird sie geschlossen.
 */

const IDLE_MS = 3000;

class TalkRelay {
  constructor({ WebSocketImpl, now } = {}) {
    this.WS = WebSocketImpl || globalThis.WebSocket;
    this.now = now || (() => Date.now());
    this.sessions = new Map();   // key -> { ws, ready, queue, last, seq, timer }
  }

  _open(url, key) {
    const ws = new this.WS(url);
    ws.binaryType = 'arraybuffer';
    const s = { ws, ready: false, queue: [], last: this.now(), seq: -1, error: null };
    ws.onmessage = (e) => {
      const t = String(e.data);
      if (t === 'bereit') {
        s.ready = true;
        for (const b of s.queue) ws.send(b);
        s.queue = [];
      } else if (t.startsWith('fehler')) {
        s.error = t;
      }
    };
    ws.onerror = () => { s.error = 'Verbindung zu Home Assistant fehlgeschlagen.'; };
    ws.onclose = () => { this.sessions.delete(key); };
    s.timer = setInterval(() => { if (this.now() - s.last > IDLE_MS) this.stop(key); }, 1000);
    if (s.timer.unref) s.timer.unref();
    this.sessions.set(key, s);
    return s;
  }

  /** Ein Paket vom Handy. seq verhindert doppelte oder alte Pakete. */
  push({ url, key, seq, data }) {
    let s = this.sessions.get(key);
    if (!s) s = this._open(url, key);
    if (s.error) { const e = s.error; this.stop(key); throw new Error(e); }
    s.last = this.now();
    if (typeof seq === 'number') {
      if (seq <= s.seq) return { ok: true, skipped: true };
      s.seq = seq;
    }
    const buf = Buffer.from(String(data || ''), 'base64');
    if (!buf.length) return { ok: true };
    if (s.ready) s.ws.send(buf);
    else if (s.queue.length < 50) s.queue.push(buf);
    return { ok: true };
  }

  stop(key) {
    const s = this.sessions.get(key);
    if (!s) return;
    clearInterval(s.timer);
    this.sessions.delete(key);
    try { s.ws.close(); } catch (e) { /* schon zu */ }
  }

  stopAll() { for (const k of [...this.sessions.keys()]) this.stop(k); }
}

module.exports = { TalkRelay, IDLE_MS };
