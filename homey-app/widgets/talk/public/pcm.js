/*
 * Homeward Sprechen: Mikrofon-Ton in das Format für Home Assistant umwandeln
 * (16 Bit, mono, 16 kHz, kleine Endung). Läuft im Widget und in den Tests.
 */
(function (root) {
  'use strict';

  /** Float32-Werte (-1..1) mit beliebiger Rate -> Int16 mit 16 kHz. */
  function toPcm16k(input, inRate) {
    const outRate = 16000;
    if (!input || !input.length) return new Int16Array(0);
    const ratio = inRate / outRate;
    const outLen = Math.floor(input.length / ratio);
    const out = new Int16Array(outLen);
    for (let i = 0; i < outLen; i++) {
      // Mittelwert über den Bereich, der zu einem Ausgabewert gehört (einfacher Tiefpass)
      const start = Math.floor(i * ratio);
      const end = Math.max(start + 1, Math.floor((i + 1) * ratio));
      let sum = 0;
      for (let j = start; j < end && j < input.length; j++) sum += input[j];
      let v = sum / (end - start);
      if (v > 1) v = 1; else if (v < -1) v = -1;
      out[i] = v < 0 ? Math.round(v * 0x8000) : Math.round(v * 0x7fff);
    }
    return out;
  }

  /** Websocket-Adresse aus der Home-Assistant-Adresse bauen. */
  function talkUrl(haUrl, key, secret) {
    const base = String(haUrl || '').replace(/\/+$/, '').replace(/^http/i, 'ws');
    return base + '/api/homeward_intercom/talk/' + encodeURIComponent(key) + '?secret=' + encodeURIComponent(secret);
  }

  /** Int16-Daten als base64 (für Homey.api). */
  function toBase64(int16) {
    const bytes = new Uint8Array(int16.buffer, int16.byteOffset, int16.byteLength);
    if (typeof Buffer !== 'undefined') return Buffer.from(bytes).toString('base64');
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }

  const api = { toPcm16k, talkUrl, toBase64 };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.HomewardPcm = api;
})(this);
