'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { startMock } = require('./mock-ha');
const { HaClient } = require('../lib/ha-client');
const { HaLink } = require('../lib/link');
const { EntityDevice } = require('../lib/entity-device');
const { describe, readCapabilities, commandFor, listDevices } = require('../lib/mapping');

const st = (entity_id, state, attributes = {}) => ({ entity_id, state, attributes });

test('Neue Arten: Skript (Aufzug rufen), Szene, Schalter-Helfer, Lüfter, Ventil', () => {
  assert.deepEqual(describe(st('script.aufzug_ruf_3og', 'off')).capabilities, ['button']);
  assert.equal(describe(st('script.aufzug_ruf_3og', 'off')).driver, 'button');
  assert.deepEqual(commandFor('script.aufzug_ruf_3og', 'button', true), { domain: 'script', action: 'turn_on', data: { entity_id: 'script.aufzug_ruf_3og' } });
  assert.equal(commandFor('scene.kino', 'button', true).action, 'turn_on');
  assert.equal(commandFor('input_button.x', 'button', true).action, 'press');
  assert.deepEqual(readCapabilities(st('input_boolean.urlaub', 'on')), { onoff: true });
  assert.equal(commandFor('input_boolean.urlaub', 'onoff', false).action, 'turn_off');
  assert.deepEqual(describe(st('fan.bad', 'off', { supported_features: 1 })).capabilities, ['onoff', 'dim']);
  assert.deepEqual(readCapabilities(st('fan.bad', 'on', { percentage: 40 })), { onoff: true, dim: 0.4 });
  assert.deepEqual(commandFor('fan.bad', 'dim', 0.5).data, { entity_id: 'fan.bad', percentage: 50 });
  assert.deepEqual(readCapabilities(st('valve.garten', 'open')), { onoff: true });
  assert.equal(commandFor('valve.garten', 'onoff', true).action, 'open_valve');
  assert.equal(describe(st('camera.haustuer', 'idle')).driver, 'camera');
});

test('Client: Kamerabild holen, nur camera.xyz erlaubt, neue Aktionen ok', async () => {
  const ha = await startMock();
  try {
    const c = new HaClient({ url: ha.url, token: ha.token });
    const img = await c.getImage('camera.haustuer');
    assert.equal(img.length, 9);
    assert.equal(img[0], 0xff);
    for (const bad of ['light.x', 'camera.', '../etc', 'camera.x/../../states', 'camera.X']) {
      await assert.rejects(() => c.getImage(bad), /ungültig/);
    }
    await c.callAction('script', 'turn_on', { entity_id: 'script.aufzug_ruf_3og' });
    assert.equal(ha.calls.at(-1).domain, 'script');
    await assert.rejects(() => c.callAction('script', 'reload', {}), /nicht erlaubt/);
    await assert.rejects(() => c.callAction('scene', 'create', {}), /nicht erlaubt/);
    await assert.rejects(() => c.callAction('camera', 'turn_off', {}), /nicht erlaubt/);
  } finally { await ha.close(); }
});

test('Kamera-Gerät liefert das Bild aus Home Assistant', async () => {
  const ha = await startMock();
  try {
    const client = () => new HaClient({ url: ha.url, token: ha.token });
    let streamFn = null;
    const homey = {
      images: { createImage: async () => ({ setStream: fn => { streamFn = fn; } }) },
      setTimeout, clearTimeout,
      app: { getClient: client, link: new HaLink({ getClient: client, intervalMs: 25 }) },
    };
    const dev = new EntityDevice({ homey, data: { id: 'camera.haustuer' }, capabilities: [] });
    await dev.onInit();
    assert.ok(dev.cameraImages.snapshot, 'Bild ist beim Gerät angemeldet');
    const chunks = [];
    await streamFn({ end: b => chunks.push(Buffer.from(b)) });
    assert.equal(Buffer.concat(chunks).length, 9);
    await dev.onDeleted();
    homey.app.link.stop();
  } finally { await ha.close(); }
});

test('Liste: Aufzug-Skript und Kamera erscheinen bei der richtigen Gruppe', async () => {
  const ha = await startMock();
  try {
    const states = await new HaClient({ url: ha.url, token: ha.token }).getStates();
    assert.ok(listDevices(states, 'button').some(d => d.data.id === 'script.aufzug_ruf_3og'));
    assert.ok(listDevices(states, 'button').some(d => d.data.id === 'button.haustuer_unlock'));
    assert.ok(listDevices(states, 'camera').some(d => d.data.id === 'camera.haustuer'));
    assert.ok(listDevices(states, 'switch').some(d => d.data.id === 'valve.garten'));
  } finally { await ha.close(); }
});
