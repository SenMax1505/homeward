'use strict';

const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

const panel = () => import(pathToFileURL(path.join(__dirname, '../../custom_components/homeward/app/www/panel.js')).href);

test('Verwaltung: Schalten wird abgelehnt', async () => {
  const { api } = await panel();
  const calls = [];
  const hass = { callWS: async (m) => { calls.push(m); return { response: {} }; } };
  await assert.rejects(api(hass, 'plans', 'POST', '/change', { part: 'timers', service: 'on_for', data: {} }));
  assert.strictEqual(calls.length, 0);
});

test('Heute: Temperatur, naechster Zeitplan und offene Fenster', async () => {
  const { today } = await panel();
  const points = [['06:00', 21], ['22:00', 18]];
  const plans = { heat: { areas: { wohnen: { selected: 'n', plans: { n: { wz: { werktag: points, wochenende: points } } } } } },
    timers: { devices: [{ entity: 'valve.g', name: 'Garten' }], plans: [{ entity: 'valve.g', start: '06:30', minutes: 20, days: [0, 1, 2, 3, 4, 5, 6] }] } };
  const states = { a: { entity_id: 'binary_sensor.f', state: 'on', attributes: { device_class: 'window', friendly_name: 'Bad' } } };
  const d = today({ log: [], guests: [] }, plans, states, new Date(2026, 11, 18, 19, 0));
  assert.deepStrictEqual([d.heat[0].temp, d.heat[0].next, d.timer.when, d.open, d.alarms], [21, ['22:00', 18], 'morgen um 06:30, 20 Minuten', ['Bad'], []]);
});
