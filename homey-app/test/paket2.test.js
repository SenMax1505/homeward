'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { ChangeWatcher } = require('../lib/changes');
const { HaClient } = require('../lib/ha-client');

test('Änderung wird erst ab dem zweiten Wert und nur für gewählte Einträge gemeldet', () => {
  const subs = new Map();
  const link = { register: (id, cb) => { subs.set(id, cb); return () => subs.delete(id); } };
  const seen = [];
  const w = new ChangeWatcher({ link, onChange: (id, t) => seen.push([id, t.old, t.new]) });
  w.set(['sensor.a', 'sensor.a', undefined]);
  const send = (s) => subs.get('sensor.a')({ state: s, attributes: {} });
  send('an'); send('an'); send('unavailable'); send('fertig');
  subs.get('sensor.a')(null);
  assert.deepStrictEqual(seen, [['sensor.a', 'an', 'fertig']]);
  w.set([]);
  assert.strictEqual(subs.size, 0);
});

test('Nachricht: nur erlaubte Ziele und Kameras', async () => {
  const calls = [];
  globalThis.fetch = async (url, opts) => {
    calls.push([url, JSON.parse(opts.body)]);
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, text: async () => '[]', json: async () => [] };
  };
  const c = new HaClient({ url: 'http://192.168.1.20:8123', token: 't' });
  await c.notify({ target: 'mobile_app_handy', message: 'Hallo', camera: 'camera.tor' });
  assert.ok(calls[0][0].endsWith('/api/services/notify/mobile_app_handy'));
  assert.strictEqual(calls[0][1].data.image, '/api/camera_proxy/camera.tor');
  await c.notify({ target: 'persistent_notification', message: 'x' });
  assert.ok(calls[1][0].endsWith('/api/services/persistent_notification/create'));
  for (const bad of [{ target: '../lock/unlock', message: 'x' }, { target: 'mobile_app_a', message: '' }, { target: 'mobile_app_a', message: 'x', camera: 'lock.a' }]) {
    await assert.rejects(c.notify(bad));
  }
  assert.strictEqual(calls.length, 2);
});
