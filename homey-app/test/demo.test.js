'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { server } = require('../../demo/demo-server');
const { HaClient } = require('../lib/ha-client');
const { listDevices } = require('../lib/mapping');

test('Demo-Server: alle Gerätegruppen werden angeboten, Klingel und Schalten gehen', async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const url = 'http://127.0.0.1:' + server.address().port;
  try {
    const c = new HaClient({ url, token: 'demo-token' });
    const states = await c.getStates();
    for (const g of ['light', 'switch', 'cover', 'lock', 'button', 'sensor', 'climate', 'vacuum', 'alarm', 'camera']) {
      assert.ok(listDevices(states, g).length >= 1, 'Gruppe ' + g);
    }
    const before = states.find(s => s.entity_id === 'event.haustuer_klingel').state;
    await new Promise(r => setTimeout(r, 15));
    const res = await fetch(url + '/demo/ring', { redirect: 'manual' });
    assert.equal(res.status, 302);
    const after = (await c.getStates()).find(s => s.entity_id === 'event.haustuer_klingel').state;
    assert.notEqual(after, before);
    await c.callAction('light', 'turn_on', { entity_id: 'light.wohnzimmer', brightness_pct: 40 });
    assert.equal((await c.getStates()).find(s => s.entity_id === 'light.wohnzimmer').state, 'on');
    assert.ok((await c.getImage('camera.haustuer')).length > 1000);
    await assert.rejects(() => new HaClient({ url, token: 'falsch' }).getStates(), /ungültig/);
  } finally { server.close(); }
});
