'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { describe, readCapabilities, commandFor, listDevices } = require('../lib/mapping');

const st = (entity_id, state, attributes = {}) => ({ entity_id, state, attributes });

test('Licht: dimmbar und nicht dimmbar', () => {
  assert.deepEqual(describe(st('light.a', 'on', { supported_color_modes: ['brightness'] })).capabilities, ['onoff', 'dim']);
  assert.deepEqual(describe(st('light.b', 'on', { supported_color_modes: ['onoff'] })).capabilities, ['onoff']);
  assert.deepEqual(readCapabilities(st('light.a', 'on', { brightness: 255 })), { onoff: true, dim: 1 });
  assert.deepEqual(readCapabilities(st('light.a', 'off', { brightness: null })), { onoff: false });
});

test('Licht: Befehle', () => {
  assert.deepEqual(commandFor('light.a', 'onoff', true), { domain: 'light', action: 'turn_on', data: { entity_id: 'light.a' } });
  assert.deepEqual(commandFor('light.a', 'dim', 0.5).data, { entity_id: 'light.a', brightness_pct: 50 });
  assert.equal(commandFor('light.a', 'dim', 0).action, 'turn_off');
});

test('Rollladen mit Position und Lamellen (zum Beispiel KNX)', () => {
  const s = st('cover.r', 'opening', { supported_features: 1 | 2 | 4 | 8 | 128, current_position: 40, current_tilt_position: 25 });
  assert.deepEqual(describe(s).capabilities, ['windowcoverings_state', 'windowcoverings_set', 'windowcoverings_tilt_set']);
  assert.deepEqual(readCapabilities(s), { windowcoverings_state: 'up', windowcoverings_set: 0.4, windowcoverings_tilt_set: 0.25 });
  assert.deepEqual(commandFor('cover.r', 'windowcoverings_set', 0.3).data, { entity_id: 'cover.r', position: 30 });
  assert.deepEqual(commandFor('cover.r', 'windowcoverings_tilt_set', 1).data, { entity_id: 'cover.r', tilt_position: 100 });
  assert.equal(commandFor('cover.r', 'windowcoverings_state', 'idle').action, 'stop_cover');
  assert.equal(commandFor('cover.r', 'windowcoverings_state', 'up').action, 'open_cover');
  assert.equal(commandFor('cover.r', 'windowcoverings_state', 'down').action, 'close_cover');
});

test('Schloss und UniFi-Öffnen-Taste', () => {
  assert.deepEqual(readCapabilities(st('lock.t', 'locked')), { locked: true });
  assert.deepEqual(readCapabilities(st('lock.t', 'unlocked')), { locked: false });
  assert.equal(commandFor('lock.t', 'locked', false).action, 'unlock');
  assert.deepEqual(describe(st('button.t_unlock', 'unknown')).capabilities, ['button']);
  assert.deepEqual(commandFor('button.t_unlock', 'button', true), { domain: 'button', action: 'press', data: { entity_id: 'button.t_unlock' } });
});

test('UniFi-Klingel (Ereignis) wird ein Alarm-Impuls, nur Anzeige', () => {
  const s = st('event.t_doorbell', '2026-12-06T10:00:00+00:00');
  assert.equal(describe(s).driver, 'sensor');
  assert.deepEqual(describe(s).capabilities, ['alarm_generic']);
  assert.equal(commandFor('event.t_doorbell', 'alarm_generic', true), null);
});

test('Sensoren rechnen Einheiten um', () => {
  assert.deepEqual(readCapabilities(st('sensor.p', '2.5', { device_class: 'power', unit_of_measurement: 'kW' })), { measure_power: 2500 });
  assert.deepEqual(readCapabilities(st('sensor.e', '1500', { device_class: 'energy', unit_of_measurement: 'Wh' })), { meter_power: 1.5 });
  assert.deepEqual(readCapabilities(st('sensor.t', '70', { device_class: 'temperature', unit_of_measurement: '°F' })), { measure_temperature: 21.11 });
  assert.deepEqual(readCapabilities(st('sensor.t', 'unknown', { device_class: 'temperature' })), {});
  assert.equal(describe(st('sensor.x', '5')), null); // ohne Geräteklasse nicht übernommen
});

test('Melder', () => {
  assert.deepEqual(readCapabilities(st('binary_sensor.f', 'on', { device_class: 'window' })), { alarm_contact: true });
  assert.deepEqual(readCapabilities(st('binary_sensor.m', 'off', { device_class: 'motion' })), { alarm_motion: false });
  assert.deepEqual(describe(st('binary_sensor.s', 'off', { device_class: 'smoke' })).capabilities, ['alarm_smoke']);
  assert.deepEqual(describe(st('binary_sensor.x', 'off', {})).capabilities, ['alarm_generic']);
});

test('Heizung', () => {
  const s = st('climate.b', 'heat', { temperature: 22, current_temperature: 20.5, min_temp: 5, max_temp: 25, target_temp_step: 0.5 });
  assert.deepEqual(readCapabilities(s), { target_temperature: 22, measure_temperature: 20.5 });
  assert.deepEqual(describe(s).capabilitiesOptions.target_temperature, { min: 5, max: 25, step: 0.5 });
  assert.deepEqual(commandFor('climate.b', 'target_temperature', 21.5).data, { entity_id: 'climate.b', temperature: 21.5 });
});

test('Alarmanlage: nur Anzeige', () => {
  assert.deepEqual(readCapabilities(st('alarm_control_panel.h', 'armed_away')), { alarm_generic: false, homealarm_state: 'armed' });
  assert.deepEqual(readCapabilities(st('alarm_control_panel.h', 'triggered')), { alarm_generic: true });
  assert.deepEqual(readCapabilities(st('alarm_control_panel.h', 'disarmed')), { alarm_generic: false, homealarm_state: 'disarmed' });
  assert.equal(commandFor('alarm_control_panel.h', 'homealarm_state', 'disarmed'), null);
});

test('Saugroboter', () => {
  assert.deepEqual(readCapabilities(st('vacuum.r', 'cleaning')), { vacuumcleaner_state: 'cleaning' });
  assert.equal(commandFor('vacuum.r', 'vacuumcleaner_state', 'docked').action, 'return_to_base');
  assert.equal(commandFor('vacuum.r', 'vacuumcleaner_state', 'cleaning').action, 'start');
});

test('Nicht unterstützte Einträge erscheinen nicht', () => {
  assert.equal(describe(st('media_player.tv', 'on')), null);
  assert.equal(describe(st('device_tracker.h', 'home')), null);
  const list = listDevices([st('light.a', 'on', { friendly_name: 'B', supported_color_modes: ['onoff'] }), st('light.b', 'on', { friendly_name: 'A', supported_color_modes: ['onoff'] }), st('switch.x', 'on')], 'light');
  assert.deepEqual(list.map(d => d.name), ['A', 'B']);
});
