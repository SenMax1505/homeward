'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { AlarmTracker, activeAlarms, openings } = require('../lib/alarms');

const bs = (id, cls, state) => ({ entity_id: 'binary_sensor.' + id, state, attributes: { device_class: cls, friendly_name: id } });

test('Art und Auslöser werden erkannt', () => {
  const states = [bs('Rauch Küche', 'smoke', 'on'), bs('Keller Wasser', 'moisture', 'on'), bs('Fenster Bad', 'window', 'on'),
    bs('Flur Bewegung', 'motion', 'on'), { entity_id: 'alarm_control_panel.haus', state: 'triggered', attributes: {} }];
  assert.deepStrictEqual(activeAlarms(states).map((a) => [a.type, a.name]),
    [['Feuer', 'Rauch Küche'], ['Wasser', 'Keller Wasser'], ['Einbruch', 'Fenster Bad']]);
  assert.deepStrictEqual(openings(states), ['Fenster Bad']);
});

test('Beginn und Ende je einmal, Ausfall des Melders beendet nichts', () => {
  const t = new AlarmTracker();
  const step = (state) => { const r = t.update([bs('r', 'smoke', state)]); return [r.started.length, r.ended.length]; };
  assert.deepStrictEqual(step('off'), [0, 0]);
  assert.deepStrictEqual(step('on'), [1, 0]);
  assert.deepStrictEqual(step('on'), [0, 0]);
  assert.deepStrictEqual(step('unavailable'), [0, 0]);
  assert.deepStrictEqual(step('on'), [0, 0]);
  assert.deepStrictEqual(step('off'), [0, 1]);
});
