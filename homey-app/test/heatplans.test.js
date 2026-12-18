'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { HaClient } = require('../lib/ha-client');
const widget = require('../widgets/heat_plans/api');

test('Heizpläne: nur erlaubte Dienste, nach dem Ändern neu lesen', async () => {
  const urls = [];
  globalThis.fetch = async (url) => {
    urls.push(url);
    const body = JSON.stringify({ service_response: { areas: {}, combinations: [] } });
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, text: async () => body, json: async () => JSON.parse(body) };
  };
  const client = new HaClient({ url: 'http://192.168.1.20:8123', token: 't' });
  const homey = { app: { getClient: () => client } };
  await widget.change({ homey, body: { service: 'select', data: { area: 'wohnen', plan: 'normal' } } });
  assert.ok(urls[0].endsWith('/api/services/homeward_heatplans/select'));
  assert.ok(urls[1].endsWith('/api/services/homeward_heatplans/get?return_response'));
  await assert.rejects(widget.change({ homey, body: { service: '../../lock/unlock' } }));
  assert.strictEqual(urls.length, 2);
});
