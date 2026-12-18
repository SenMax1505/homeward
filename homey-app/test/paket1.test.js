'use strict';

const test = require('node:test');
const assert = require('node:assert');
const m = require('../lib/mapping');
const { ALLOWED_ACTIONS } = require('../lib/ha-client');

const ok = (c) => assert.ok(ALLOWED_ACTIONS.has(c.domain + '.' + c.action), c.action);

test('Licht: Farbe und warm/kalt', () => {
  const s = { entity_id: 'light.a', state: 'on', attributes: { supported_color_modes: ['hs', 'color_temp'], color_mode: 'color_temp', color_temp_kelvin: 2000, min_color_temp_kelvin: 2000, max_color_temp_kelvin: 6000, hs_color: [180, 50] } };
  assert.deepStrictEqual(m.describe(s).capabilities, ['onoff', 'dim', 'light_hue', 'light_saturation', 'light_temperature', 'light_mode']);
  const r = m.readCapabilities(s);
  assert.deepStrictEqual([r.light_temperature, r.light_hue, r.light_saturation, r.light_mode], [1, 0.5, 0.5, 'temperature']);
  const warm = m.commandFor('light.a', 'light_temperature', 1, { attributes: s.attributes });
  assert.strictEqual(warm.data.color_temp_kelvin, 2000);
  const col = m.commandFor('light.a', 'light_hue', 0.25, { light_saturation: 0.5 });
  assert.deepStrictEqual(col.data.hs_color, [90, 50]);
  assert.deepStrictEqual(m.describe({ entity_id: 'light.b', state: 'on', attributes: { supported_color_modes: ['onoff'] } }).capabilities, ['onoff']);
});

test('Heizung: Modus wählen', () => {
  const s = { entity_id: 'climate.bad', state: 'heat', attributes: { hvac_modes: ['off', 'heat'], temperature: 21 } };
  assert.ok(m.describe(s).capabilities.includes('ha_mode'));
  assert.strictEqual(m.readCapabilities(s).ha_mode, 'heat');
  const c = m.commandFor('climate.bad', 'ha_mode', 'off');
  assert.strictEqual(c.data.hvac_mode, 'off');
  ok(c);
});

test('Musik und Fernseher', () => {
  const s = { entity_id: 'media_player.wz', state: 'playing', attributes: { supported_features: 1 | 4 | 8 | 16 | 32 | 128 | 256 | 16384, volume_level: 0.3, media_title: 'Lied' } };
  const [dev] = m.listDevices([s], 'media');
  assert.ok(dev.capabilities.includes('speaker_next') && dev.capabilities.includes('volume_mute'));
  assert.strictEqual(m.readCapabilities(s).speaker_track, 'Lied');
  for (const [cap, v] of [['speaker_playing', false], ['speaker_next', true], ['speaker_prev', true], ['volume_set', 0.5], ['volume_mute', true], ['onoff', false]]) ok(m.commandFor('media_player.wz', cap, v));
});
