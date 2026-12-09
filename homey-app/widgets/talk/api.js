'use strict';

const { HaClient, normalizeUrl } = require('../../lib/ha-client');

/* Nur Lesen und genau zwei Aktionen: Bild holen, Tür öffnen (button.press oder lock.unlock). */

/* Türen und Klingel gehören zum Haus: ist der Haus-Home-Assistant eingetragen, wird er genommen. */
function conn(homey) {
  const hu = homey.settings.get('house_url'), ht = homey.settings.get('house_token');
  if (hu && ht) return { url: hu, token: ht };
  return { url: homey.settings.get('ha_url'), token: homey.settings.get('ha_token') };
}

function client(homey) {
  return new HaClient(conn(homey));
}

async function loadDoors(homey, fetchImpl) {
  const url = normalizeUrl(conn(homey).url);
  const secret = String(homey.settings.get('talk_secret') || '');
  if (!secret) throw new Error('Sprech-Geheimwort fehlt in den App-Einstellungen.');
  const f = fetchImpl || globalThis.fetch;
  const res = await f(url + '/api/homeward_intercom/doors', { headers: { 'X-Homeward-Secret': secret } });
  if (!res.ok) throw new Error('Home Assistant lehnt ab (' + res.status + '). Geheimwort prüfen.');
  const doors = await res.json();
  return { haUrl: url, secret, doors: Array.isArray(doors) ? doors : [] };
}

const { TalkRelay } = require('./relay');
const { talkUrl } = require('./public/pcm');
const relay = new TalkRelay();
let cache = { at: 0, value: null };
async function doorsCached(homey) {
  if (!cache.value || Date.now() - cache.at > 60000) cache = { at: Date.now(), value: await loadDoors(homey) };
  return cache.value;
}

module.exports = {
  loadDoors,
  relay,
  _resetCache() { cache = { at: 0, value: null }; },

  /** Ton-Paket vom Handy (base64, PCM 16 Bit mono 16 kHz). Geht auch unterwegs über den Homey. */
  async talk({ homey, body }) {
    const key = String((body && body.key) || '');
    const { haUrl, secret, doors } = await doorsCached(homey);
    if (!doors.some((d) => d.key === key)) throw new Error('Diese Tür ist nicht freigegeben.');
    if (body && body.stop) { relay.stop(key); return { ok: true }; }
    return relay.push({ url: talkUrl(haUrl, key, secret), key, seq: body.seq, data: body.data });
  },

  async config({ homey }) {
    return loadDoors(homey);
  },

  async image({ homey, query }) {
    const camera = String((query && query.camera) || '');
    if (!/^camera\.[a-z0-9_]+$/.test(camera)) throw new Error('Kamera ungültig.');
    const buf = await client(homey).getImage(camera);
    return { data: 'data:image/jpeg;base64,' + Buffer.from(buf).toString('base64') };
  },

  async open({ homey, body }) {
    const target = String((body && body.unlock) || '');
    const { doors } = await loadDoors(homey);
    if (!doors.some((d) => d.unlock === target)) throw new Error('Diese Tür ist nicht freigegeben.');
    const [domain] = target.split('.');
    if (domain === 'lock') await client(homey).callAction('lock', 'unlock', { entity_id: target });
    else if (domain === 'button') await client(homey).callAction('button', 'press', { entity_id: target });
    else throw new Error('Tür ungültig.');
    return { ok: true };
  },
};
