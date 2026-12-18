'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { HaClient } = require('../lib/ha-client');

test('Gäste-Code: nur mit Angaben, Code kommt zurück', async () => {
  const calls = [];
  globalThis.fetch = async (url, opts) => {
    calls.push([url, opts.body]);
    const body = JSON.stringify({ service_response: { pin: '67203419' } });
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, text: async () => body, json: async () => JSON.parse(body) };
  };
  const client = new HaClient({ url: 'http://192.168.1.20:8123', token: 't' });
  const guest = await client.createGuest({ name: 'Party', doors: 'Gartentor, Balkontür', hours: 6 });
  assert.strictEqual(guest.pin, '67203419');
  assert.ok(calls[0][0].endsWith('/api/services/homeward_access/create_guest?return_response'));
  assert.deepStrictEqual(JSON.parse(calls[0][1]).doors, ['Gartentor', 'Balkontür']);
  await assert.rejects(client.createGuest({ name: '', doors: 'x', hours: 1 }));
  await assert.rejects(client.createGuest({ name: 'x', doors: '', hours: 1 }));
  assert.strictEqual(calls.length, 1);
});
