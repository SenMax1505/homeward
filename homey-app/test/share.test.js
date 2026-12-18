'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { HaClient } = require('../lib/ha-client');

test('Systeme: nur lesen und setzen', async () => {
  const urls = [];
  globalThis.fetch = async (url) => {
    urls.push(url);
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, text: async () => '[]', json: async () => [] };
  };
  const c = new HaClient({ url: 'http://192.168.1.20:8123', token: 't' });
  await c.share('set', { entity: 'light.a', systems: ['apple'] });
  assert.ok(urls[0].endsWith('/api/services/homeward_share/set'));
  await assert.rejects(c.share('../lock/unlock', {}));
  assert.strictEqual(urls.length, 1);
});
