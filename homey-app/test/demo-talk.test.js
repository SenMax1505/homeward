'use strict';

/* Simulation: Widget "Tür: Sprechen" -> Homey (Weiterleitung) -> Demo-Home-Assistant, wie unterwegs. */
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const { server, talk, TALK_SECRET } = require(path.join(__dirname, '..', '..', 'demo', 'demo-server.js'));
const api = require('../widgets/talk/api.js');
const { toPcm16k, toBase64 } = require('../widgets/talk/public/pcm.js');

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

test('Ton vom Handy geht über den Homey zur Tür', async () => {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  try {
    api._resetCache();
    const homey = { settings: { get: (k) => ({ ha_url: 'http://127.0.0.1:' + port, ha_token: 'demo-token', talk_secret: TALK_SECRET })[k] } };
    const cfg = await api.config({ homey });
    const key = cfg.doors[0].key;
    const before = talk.bytes;
    // 1 Sekunde Ton (48 kHz) in 4 Paketen à 250 ms, wie das Widget sie schickt
    for (let p = 0; p < 4; p++) {
      const mic = new Float32Array(12000);
      for (let i = 0; i < mic.length; i++) mic[i] = 0.3 * Math.sin((2 * Math.PI * 440 * (p * 12000 + i)) / 48000);
      await api.talk({ homey, body: { key, seq: p, data: toBase64(toPcm16k(mic, 48000)) } });
    }
    await api.talk({ homey, body: { key, seq: 2, data: toBase64(new Int16Array(100)) } });   // altes Paket: verworfen
    await wait(300);
    await api.talk({ homey, body: { key, stop: true } });
    await wait(200);
    assert.strictEqual(talk.bytes - before, 32000);
    await assert.rejects(api.talk({ homey, body: { key: 'fremd', seq: 0, data: '' } }), /nicht freigegeben/);
  } finally {
    api.relay.stopAll();
    await new Promise((r) => server.close(r));
  }
});
