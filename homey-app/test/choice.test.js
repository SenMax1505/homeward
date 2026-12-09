'use strict';

/* Auswahl (Lademodus) und Zahl (Ladeleistung) aus Home Assistant in Homey; Taster lösen Homey-Abläufe aus. */
const test = require('node:test');
const assert = require('node:assert');
const { describe, readCapabilities, commandFor } = require('../lib/mapping');
const { ALLOWED_ACTIONS } = require('../lib/ha-client');

const MODE = { entity_id: 'input_select.lademodus', state: 'solar', attributes: { friendly_name: 'Lademodus', options: ['aus', 'solar', 'solar_batterie', 'eco'] } };
const KW = { entity_id: 'input_number.ladeleistung', state: '3', attributes: { friendly_name: 'Ladeleistung', min: 0, max: 50, step: 1, unit_of_measurement: 'kW' } };

test('Lademodus als Auswahl', () => {
  const d = describe(MODE);
  assert.strictEqual(d.driver, 'choice');
  assert.deepStrictEqual(d.capabilitiesOptions.ha_option.values.map((v) => v.id), ['aus', 'solar', 'solar_batterie', 'eco']);
  assert.strictEqual(readCapabilities(MODE).ha_option, 'solar');
  const c = commandFor('input_select.lademodus', 'ha_option', 'eco');
  assert.deepStrictEqual(c, { domain: 'input_select', action: 'select_option', data: { entity_id: 'input_select.lademodus', option: 'eco' } });
  assert.ok(ALLOWED_ACTIONS.has('input_select.select_option'));
});

test('Ladeleistung als Zahl (z. B. 3 kW)', () => {
  const d = describe(KW);
  assert.deepStrictEqual([d.capabilitiesOptions.ha_number.min, d.capabilitiesOptions.ha_number.max], [0, 50]);
  assert.strictEqual(readCapabilities(KW).ha_number, 3);
  assert.deepStrictEqual(commandFor('input_number.ladeleistung', 'ha_number', 3).data, { entity_id: 'input_number.ladeleistung', value: 3 });
  assert.ok(ALLOWED_ACTIONS.has('input_number.set_value'));
});

test('Taster löst Homey-Ablauf mit Art aus', async () => {
  const { EntityDevice } = require('../lib/entity-device');
  const fired = [];
  const homey = { flow: { getDeviceTriggerCard: () => ({ trigger: async (dev, tokens) => fired.push(tokens.art) }) } };
  const dev = Object.create(EntityDevice.prototype);
  dev.homey = homey;
  dev.setCapabilityValue = async () => {};
  dev.homey.setTimeout = (f) => 0; dev.homey.clearTimeout = () => {};
  dev._onEvent({ state: 't0', attributes: { event_type: 'single' } });          // Ausgangspunkt: nichts
  dev._onEvent({ state: 't1', attributes: { event_type: 'double_press' } });
  dev._onEvent({ state: 't2', attributes: { event_type: 'long_press' } });
  assert.deepStrictEqual(fired, ['doppelt', 'lang']);
});
