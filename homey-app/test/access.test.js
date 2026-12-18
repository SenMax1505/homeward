'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { HaClient } = require('../lib/ha-client');
const widget = require('../widgets/access_log/api');

test('Zugänge: nur erlaubte Dienste, Verlauf kommt durch', async () => {
  const urls = [];
  globalThis.fetch = async (url) => {
    urls.push(url);
    const body = JSON.stringify({ service_response: { entries: [{ who: 'Jemand anderes', door: 'Gartentor', ok: true }] } });
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, text: async () => body, json: async () => JSON.parse(body) };
  };
  const client = new HaClient({ url: 'http://192.168.1.20:8123', token: 't' });
  await assert.rejects(client.access('remove_person', {}));
  assert.strictEqual(urls.length, 0);
  const rows = await widget.history({ homey: { app: { getClient: () => client } } });
  assert.strictEqual(rows[0].who, 'Jemand anderes');
  assert.ok(urls[0].endsWith('/api/services/homeward_access/history?return_response'));
});
