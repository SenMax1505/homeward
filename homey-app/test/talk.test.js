'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { toPcm16k, talkUrl } = require('../widgets/talk/public/pcm.js');
const api = require('../widgets/talk/api.js');

function fakeHomey(settings) {
  return { settings: { get: (k) => settings[k] } };
}

const DOORS = [
  { key: 'haustuer', name: 'Haustür', camera: 'camera.haustuer', unlock: 'button.haustuer_unlock' },
  { key: 'einfahrt', name: 'Einfahrt', camera: 'camera.einfahrt', unlock: 'lock.tor' },
];

function installFetch(log) {
  globalThis.fetch = async (url, opts = {}) => {
    log.push([opts.method || 'GET', url, opts.body || null]);
    if (url.includes('/api/homeward_intercom/doors')) {
      const ok = (opts.headers && opts.headers['X-Homeward-Secret']) === 'geheim-geheim-1234' && !url.includes('secret=');
      return { ok, status: ok ? 200 : 401, json: async () => DOORS };
    }
    if (url.includes('/api/services/')) {
      return { ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => [], text: async () => '[]' };
    }
    return { ok: false, status: 404, json: async () => ({}), text: async () => '' };
  };
}

test('Mikrofon 48 kHz wird zu 16 kHz, 16 Bit', () => {
  const n = 4800;
  const f = new Float32Array(n);
  for (let i = 0; i < n; i++) f[i] = 0.5 * Math.sin((2 * Math.PI * 440 * i) / 48000);
  const out = toPcm16k(f, 48000);
  assert.strictEqual(out.length, 1600);
  assert.ok(Math.max(...out) > 15000 && Math.max(...out) <= 16384);
  assert.strictEqual(toPcm16k(new Float32Array([2, -2]), 16000)[0], 32767);   // Übersteuerung wird begrenzt
  assert.strictEqual(toPcm16k(new Float32Array([2, -2]), 16000)[1], -32768);
  assert.strictEqual(toPcm16k(null, 48000).length, 0);
});

test('Websocket-Adresse', () => {
  assert.strictEqual(talkUrl('http://192.168.1.20:8123/', 'haus tür', 'a&b'),
    'ws://192.168.1.20:8123/api/homeward_intercom/talk/haus%20t%C3%BCr?secret=a%26b');
  assert.ok(talkUrl('https://ha.local', 'x', 'y').startsWith('wss://'));
});

test('Türen laden, nur mit Geheimwort', async () => {
  const log = [];
  installFetch(log);
  const ok = await api.config({ homey: fakeHomey({ ha_url: 'http://10.0.0.2:8123', ha_token: 't', talk_secret: 'geheim-geheim-1234' }) });
  assert.strictEqual(ok.doors.length, 2);
  await assert.rejects(api.config({ homey: fakeHomey({ ha_url: 'http://10.0.0.2:8123', ha_token: 't', talk_secret: 'falsch' }) }), /Geheimwort/);
  await assert.rejects(api.config({ homey: fakeHomey({ ha_url: 'http://10.0.0.2:8123', ha_token: 't' }) }), /fehlt/);
});

test('Öffnen nur für freigegebene Türen', async () => {
  const log = [];
  installFetch(log);
  const homey = fakeHomey({ ha_url: 'http://10.0.0.2:8123', ha_token: 't', talk_secret: 'geheim-geheim-1234' });
  await api.open({ homey, body: { unlock: 'button.haustuer_unlock' } });
  assert.ok(log.some(([m, u]) => m === 'POST' && u.endsWith('/api/services/button/press')));
  await api.open({ homey, body: { unlock: 'lock.tor' } });
  assert.ok(log.some(([m, u]) => m === 'POST' && u.endsWith('/api/services/lock/unlock')));
  await assert.rejects(api.open({ homey, body: { unlock: 'lock.alarmanlage' } }), /nicht freigegeben/);
});

test('Bild nur von echten Kamera-Namen', async () => {
  await assert.rejects(api.image({ homey: fakeHomey({}), query: { camera: '../../api/states' } }), /ungültig/);
});
