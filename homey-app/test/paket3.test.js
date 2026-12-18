'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { describe, readCapabilities, commandFor } = require('../lib/mapping');
const { HaClient, ALLOWED_ACTIONS } = require('../lib/ha-client');

test('Warmwasser: Temperatur und Betriebsart', () => {
  const s = { entity_id: 'water_heater.boiler', state: 'eco', attributes: { operation_list: ['eco', 'off'], operation_mode: 'eco', temperature: 55, current_temperature: 48 } };
  assert.deepStrictEqual(describe(s).capabilities, ['target_temperature', 'measure_temperature', 'ha_mode']);
  assert.strictEqual(readCapabilities(s).target_temperature, 55);
  for (const c of [commandFor(s.entity_id, 'target_temperature', 50), commandFor(s.entity_id, 'ha_mode', 'off'), commandFor('timer.ei', 'onoff', true), commandFor('timer.ei', 'onoff', false)]) {
    assert.ok(ALLOWED_ACTIONS.has(c.domain + '.' + c.action));
  }
});

test('Zeitschaltuhr: nur erlaubte Dienste', async () => {
  const urls = [];
  globalThis.fetch = async (url) => {
    urls.push(url);
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, text: async () => '[]', json: async () => [] };
  };
  const c = new HaClient({ url: 'http://192.168.1.20:8123', token: 't' });
  await c.timers('on_for', { entity: 'switch.a', minutes: 5 });
  assert.ok(urls[0].endsWith('/api/services/homeward_timers/on_for'));
  await assert.rejects(c.timers('../lock/unlock', {}));
  assert.strictEqual(urls.length, 1);
});
