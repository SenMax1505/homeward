'use strict';

/* Zwei Home Assistants: eigene Wohnung und Haus. Geräte beider erscheinen, das Haus mit "Haus: ". */
const test = require('node:test');
const assert = require('node:assert');
const { listAll } = require('../lib/entity-driver');

const OWN = [{ entity_id: 'light.wohnzimmer', state: 'on', attributes: { friendly_name: 'Wohnzimmer', supported_color_modes: ['onoff'] } }];
const HOUSE = [
  { entity_id: 'light.garten', state: 'off', attributes: { friendly_name: 'Garten', supported_color_modes: ['onoff'] } },
  { entity_id: 'light.treppenhaus', state: 'off', attributes: { friendly_name: 'Treppenhaus', supported_color_modes: ['onoff'] } },
];
const clients = { own: { getStates: async () => OWN }, house: { getStates: async () => HOUSE } };

test('Geräte aus Wohnung und Haus, mit Quelle', async () => {
  const list = await listAll(['own', 'house'], (s) => clients[s], 'light');
  const names = list.map((d) => d.name);
  assert.deepStrictEqual(names, ['Wohnzimmer', 'Haus: Garten', 'Haus: Treppenhaus']);
  assert.strictEqual(list[0].data.source, 'own');
  assert.strictEqual(list[1].data.source, 'house');
  assert.strictEqual(list[1].data.id, 'light.garten');
});

test('Nur Wohnung eingerichtet: keine Haus-Geräte', async () => {
  const list = await listAll(['own'], (s) => clients[s], 'light');
  assert.strictEqual(list.length, 1);
});

test('Widget nimmt für Türen den Haus-Home-Assistant', async () => {
  const api = require('../widgets/talk/api.js');
  const seen = [];
  globalThis.fetch = async (url) => { seen.push(url); return { ok: true, status: 200, json: async () => [] }; };
  const homey = { settings: { get: (k) => ({ ha_url: 'http://10.0.0.2:8123', ha_token: 'a', house_url: 'http://10.0.0.9:8123', house_token: 'b', talk_secret: 'geheim-geheim-1234' })[k] } };
  await api.config({ homey });
  assert.ok(seen[0].startsWith('http://10.0.0.9:8123/'));
});
